"""Operasyon API'leri: konteynerler, kamyonlar, canlı dispatch, QR, analiz.

Canlı dispatch motoru sunucu tarafında zamana dayalıdır: her dispatch kaydı başlangıç zamanı,
sokak geometrisi ve animasyon süresi tutar. Herhangi bir istek geldiğinde `advance_simulation`
geçen süreye göre kamyonları rota üzerinde ilerletir, ulaşılan konteynerleri "Boşaltıldı"
olarak işaretler (tekrar yeşil) ve tesise varan kamyonu boşaltıp "Müsait" yapar.
Böylece birden çok panel/telefon aynı canlı durumu görür ve sayfa yenilense de akış bozulmaz.
"""
from __future__ import annotations

import io
import json
import logging
import os
import random
import secrets
import string
import socket
import threading
from datetime import datetime
from urllib.parse import urlsplit

import qrcode
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from app.database import db_backend_name, get_db
from app.models import (AppSetting, C_FULL_URGENT, C_NORMAL, C_WARNING, D_ACTIVE, D_COMPLETED, D_REROUTED, T_AVAILABLE,
                        T_EN_ROUTE, T_OUT_OF_SERVICE, Container, Depot, DispatchLog, StaffUser, Truck, utcnow)
from app.routers.auth import get_current_staff, hash_password, require_admin
from app.schemas import (ContainerCreate, ContainerOut, LocationIn, SensorIn, StopDoneIn, TempPasswordOut, DepotOut, DispatchOut, PublicContainerOut, ReportResult, SettingsIn, StaffOut,
                         StaffUpdate, StateOut, StopOut, TruckCreate, TruckOut, TruckUpdate)
from app.services import ratelimit, routing
from app.services.overpass import load_buca_containers

log = logging.getLogger("ecoroute.ops")

SIM_SPEEDUP = float(os.getenv("SIM_SPEEDUP", "12"))         # gerçek süre / animasyon süresi
ANIM_MIN_S, ANIM_MAX_S = 25.0, 120.0
WARNING_THRESHOLD = 75
EXTRA_PICKUP_RADIUS_M = float(os.getenv("EXTRA_PICKUP_RADIUS_M", "1500"))
LOAD_PER_FULL_CONTAINER = 22.0  # %100 dolu bir konteyner kamyon kapasitesinin ~%22'sini doldurur
USE_OSRM = os.getenv("DISABLE_OSRM", "").lower() not in {"1", "true", "yes"}

ENGINE_LOCK = threading.RLock()

public_router = APIRouter(tags=["Vatandaş QR (Kayıtsız)"])
router = APIRouter(prefix="/api", tags=["Operasyon (Personel)"], dependencies=[Depends(get_current_staff)])


# ================================================================ yardımcılar
def status_for_fill(fill: int) -> str:
    return C_WARNING if fill >= WARNING_THRESHOLD else C_NORMAL


def iso(dt: datetime | None) -> str | None:
    return None if dt is None else dt.isoformat() + "Z"


def get_depot(db: Session) -> Depot:
    depot = db.scalar(select(Depot).limit(1))
    if depot is None:
        raise HTTPException(503, "Boşaltma tesisi tanımlı değil")
    return depot


def depot_stop(depot: Depot) -> routing.Stop:
    return routing.Stop("depot", "DEPO", depot.name, depot.lat, depot.lon)


def container_stop(c: Container) -> routing.Stop:
    return routing.Stop("container", c.code, f"{c.neighborhood} — {c.street}", c.lat, c.lon, fill=c.fill_level)


def load_geometry(d: DispatchLog) -> list[routing.Point]:
    return [tuple(p) for p in json.loads(d.geometry_json or "[]")]


def load_stops(d: DispatchLog) -> list[dict]:
    return json.loads(d.stops_json or "[]")


def elapsed_frac(d: DispatchLog, now: datetime) -> tuple[float, float]:
    elapsed = max(0.0, (now - d.started_at).total_seconds())
    return elapsed, (1.0 if d.anim_duration_s <= 0 else min(1.0, elapsed / d.anim_duration_s))


# Çalışma modu: True → demo simülasyonu (kamyon rotada zamana göre ilerler, varınca otomatik boşaltır)
#               False → gerçek mod (kamyon konumu sürücünün telefonundan gelir, sürücü "Boşalttım" ile onaylar)
SIM_STATE = {"on": os.getenv("SIMULATION_MODE", "1") not in {"0", "false", "False"}}


def refresh_sim_mode(db: Session) -> bool:
    row = db.get(AppSetting, "simulation_mode")
    if row is not None:
        SIM_STATE["on"] = row.value not in {"0", "0.0"}
    return SIM_STATE["on"]


def dispatch_position(d: DispatchLog, now: datetime) -> routing.Point:
    if not SIM_STATE["on"]:
        sess = object_session(d)
        truck = sess.get(Truck, d.truck_id) if sess is not None else None
        if truck is not None:
            return (truck.lat, truck.lon)
    geom = load_geometry(d)
    if not geom:
        return (0.0, 0.0)
    _, frac = elapsed_frac(d, now)
    return routing.interpolate(geom, routing.cumulative_lengths(geom), frac)


LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "0.0.0.0", "::1", "[::1]"}


def lan_ip() -> str | None:
    """Bilgisayarın yerel ağ (Wi-Fi) IP adresini bulur. Paket gönderilmez, yalnızca yönlendirme tablosuna bakılır."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
        return None if ip.startswith("127.") else ip
    except Exception:
        return None


def public_base_url(request: Request) -> str:
    """QR kodlarına yazılacak adres.

    1) PUBLIC_BASE_URL tanımlıysa o (Render, ngrok, cloudflared vb.)
    2) Proxy arkasındaysa X-Forwarded-* başlıkları (Render https adresi)
    3) Panel 127.0.0.1/localhost'tan açıldıysa telefonların erişebilmesi için yerel ağ IP'si
    """
    env = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if env:
        return env + "/"
    base = str(request.base_url)
    proto = request.headers.get("x-forwarded-proto")
    host = request.headers.get("x-forwarded-host") or request.headers.get("host")
    if proto and host:  # Render / reverse proxy arkasında https adresini koru
        base = f"{proto.split(',')[0].strip()}://{host.split(',')[0].strip()}/"
    parts = urlsplit(base)
    if (parts.hostname or "").lower() in LOOPBACK_HOSTS:
        ip = lan_ip()
        if ip:
            base = f"{parts.scheme}://{ip}:{parts.port or 8000}/"
    return base if base.endswith("/") else base + "/"


# ================================================================ simülasyon motoru
def _serve_container(db: Session, truck: Truck, code: str, now: datetime) -> None:
    c = db.scalar(select(Container).where(Container.code == code))
    if c is None:
        return
    truck.load_pct = min(100.0, truck.load_pct + LOAD_PER_FULL_CONTAINER * c.fill_level / 100.0)
    c.fill_level = 5
    c.status = C_NORMAL
    c.reported_at = None
    c.assigned_truck_id = None
    c.last_emptied_at = now


def advance_simulation(db: Session) -> None:
    """Aktif dispatch'leri geçen süreye göre ilerletir (idempotent). Gerçek modda hiçbir şey yapmaz."""
    if not refresh_sim_mode(db):
        return
    with ENGINE_LOCK:
        now = utcnow()
        actives = db.scalars(select(DispatchLog).where(DispatchLog.status == D_ACTIVE)).all()
        changed = False
        for d in actives:
            truck = db.get(Truck, d.truck_id)
            if truck is None:
                continue
            _, frac = elapsed_frac(d, now)
            stops = load_stops(d)
            for s in stops:
                if not s.get("served") and s["frac"] <= frac + 1e-9:
                    if s["type"] == "container":
                        _serve_container(db, truck, s["code"], now)
                    else:  # Boşaltma tesisi: yükü boşalt
                        truck.load_pct = 0.0
                    s["served"] = True
                    changed = True
            d.stops_json = json.dumps(stops, ensure_ascii=False)
            geom = load_geometry(d)
            if geom:
                lat, lon = routing.interpolate(geom, routing.cumulative_lengths(geom), frac)
                truck.lat, truck.lon = lat, lon
                changed = True
            if frac >= 1.0:
                depot = get_depot(db)
                d.status, d.completed_at = D_COMPLETED, now
                truck.status, truck.load_pct = T_AVAILABLE, 0.0
                truck.lat, truck.lon = depot.lat, depot.lon  # tesiste beklemeye geçer
        if changed or actives:
            db.commit()


def _active_dispatch_with(db: Session, code: str) -> DispatchLog | None:
    for d in db.scalars(select(DispatchLog).where(DispatchLog.status == D_ACTIVE)).all():
        if any(s["code"] == code and not s.get("served") for s in load_stops(d)):
            return d
    return None


def _close_for_reroute(db: Session, d: DispatchLog, now: datetime, exclude_code: str) -> tuple[Truck, routing.Point, list[routing.Stop]]:
    truck = db.get(Truck, d.truck_id)
    pos = dispatch_position(d, now)
    remaining = []
    for s in load_stops(d):
        if s["type"] == "container" and not s.get("served") and s["code"] != exclude_code:
            c = db.scalar(select(Container).where(Container.code == s["code"]))
            if c is not None:
                remaining.append(container_stop(c))
    d.status, d.completed_at = D_REROUTED, now
    d.note = ((d.note + " | " if d.note else "") + f"{exclude_code} acil ihbarı için yeniden yönlendirildi")[:255]
    truck.lat, truck.lon = pos
    return truck, pos, remaining


def _pick_extras(db: Session, first: Container, truck: Truck, already: list[routing.Stop]) -> list[routing.Stop]:
    """Kapasite elverdiğince yakındaki sarı (>=%75) konteynerleri rotaya ekler (2-Opt ile sıralanacak)."""
    projected = truck.load_pct + LOAD_PER_FULL_CONTAINER * first.fill_level / 100.0
    projected += sum(LOAD_PER_FULL_CONTAINER * s.fill / 100.0 for s in already)
    codes = {first.code} | {s.code for s in already}
    cands = db.scalars(select(Container).where(Container.status == C_WARNING,
                                               Container.assigned_truck_id.is_(None))).all()
    cands = sorted((c for c in cands if c.code not in codes),
                   key=lambda c: routing.haversine_m((c.lat, c.lon), (first.lat, first.lon)))
    extras = list(already)
    for c in cands:
        if routing.haversine_m((c.lat, c.lon), (first.lat, first.lon)) > EXTRA_PICKUP_RADIUS_M:
            break
        add = LOAD_PER_FULL_CONTAINER * c.fill_level / 100.0
        if projected + add > 100.0 or len(extras) >= 4:
            break
        projected += add
        extras.append(container_stop(c))
    return extras


def _remaining_load(db: Session, d: DispatchLog, truck: Truck) -> float:
    """Kamyonun şu anki yükü + rotasında henüz boşaltmadığı konteynerlerin tahmini yükü (%)."""
    load = truck.load_pct
    for s in load_stops(d):
        if s["type"] == "container" and not s.get("served"):
            cc = db.scalar(select(Container).where(Container.code == s["code"]))
            if cc is not None:
                load += LOAD_PER_FULL_CONTAINER * cc.fill_level / 100.0
    return load


def _choose_truck(db: Session, c: Container, now: datetime):
    """Konteynere gidecek kamyonu seçer.

    1) Tesisteki en yakın boş kamyon
    2) Yoldaki kamyonlardan, bu konteyneri alacak yeri olanların en yakını
    Hangisi konteynere daha yakınsa o gider. Yoldaki kamyonların hiçbirinde yer yoksa ve tesiste
    de boş kamyon yoksa son çare olarak en yakın görevdeki kamyon yönlendirilir.
    Dönüş: ("available", truck, None) | ("busy", None, dispatch) | (None, None, None)
    """
    target = (c.lat, c.lon)
    new_load = LOAD_PER_FULL_CONTAINER * c.fill_level / 100.0

    best_free, free_dist = None, float("inf")
    for t in db.scalars(select(Truck).where(Truck.status == T_AVAILABLE)).all():
        dd = routing.haversine_m((t.lat, t.lon), target)
        if dd < free_dist:
            best_free, free_dist = t, dd

    best_busy, busy_dist = None, float("inf")
    actives = db.scalars(select(DispatchLog).where(DispatchLog.status == D_ACTIVE)).all()
    for d in actives:
        truck = db.get(Truck, d.truck_id)
        if truck is None:
            continue
        if _remaining_load(db, d, truck) + new_load > 100.0:
            continue  # bu kamyonda yer yok
        dd = routing.haversine_m(dispatch_position(d, now), target)
        if dd < busy_dist:
            best_busy, busy_dist = d, dd

    if best_busy is not None and busy_dist < free_dist:
        return "busy", None, best_busy
    if best_free is not None:
        return "available", best_free, None
    if actives:  # son çare: yer olmasa da en yakın görevdeki kamyon
        return "busy", None, min(actives, key=lambda d: routing.haversine_m(dispatch_position(d, now), target))
    return None, None, None


def dispatch_for(db: Session, c: Container, trigger: str) -> DispatchLog | None:
    """Acil konteynere en uygun kamyonu yönlendirir (yoldaki boş yeri olan kamyon dahil)."""
    now = utcnow()
    depot = get_depot(db)
    carried: list[routing.Stop] = []
    note = ""

    existing = _active_dispatch_with(db, c.code)
    if existing is not None:
        # Konteyner zaten bir rotadaydı (ör. ek durak) → aynı kamyonda 1. sıraya al
        truck, start, carried = _close_for_reroute(db, existing, now, c.code)
        note = "Mevcut rotada 1. sıraya alındı"
        trigger_used = "REROUTE"
    else:
        kind, free_truck, busy = _choose_truck(db, c, now)
        if kind is None:
            log.warning("Filoda atanabilecek kamyon yok; %s kuyrukta bekliyor", c.code)
            return None
        if kind == "available":
            truck = free_truck
            start = (truck.lat, truck.lon)
            trigger_used = trigger
            note = "Tesisteki en yakın boş kamyon atandı"
        else:
            truck, start, carried = _close_for_reroute(db, busy, now, c.code)
            trigger_used = "REROUTE"
            note = "Yoldaki en yakın kamyon (boş yeri var) yönlendirildi"

    # Kamyonun rotasında daha önce bildirilmiş acil bir konteyner varsa önce ona gider,
    # yeni konteyner 2-Opt ile rotaya en kısa olacak yere eklenir.
    first = c
    for stop in carried:
        prev = db.scalar(select(Container).where(Container.code == stop.code))
        if prev is not None and prev.status == C_FULL_URGENT:
            first = prev
            carried = [x for x in carried if x.code != prev.code] + [container_stop(c)]
            break
    extras = _pick_extras(db, first, truck, carried)
    plan = routing.plan_dispatch(start, container_stop(first), extras, depot_stop(depot), use_osrm=USE_OSRM)
    anim = max(ANIM_MIN_S, min(ANIM_MAX_S, plan.duration_s / SIM_SPEEDUP))

    d = DispatchLog(truck_id=truck.id, container_id=first.id, trigger=trigger_used, status=D_ACTIVE,
                    routing_source=plan.source, distance_m=plan.distance_m, duration_s=plan.duration_s,
                    anim_duration_s=anim,
                    geometry_json=json.dumps([[round(p[0], 6), round(p[1], 6)] for p in plan.geometry]),
                    stops_json=json.dumps([s.as_dict() for s in plan.stops], ensure_ascii=False),
                    started_at=now, note=f"{note} (matris: {plan.matrix_source}, 2-Opt)"[:255])
    db.add(d)
    truck.status = T_EN_ROUTE
    for s in plan.stops:
        if s.type == "container":
            cc = db.scalar(select(Container).where(Container.code == s.code))
            if cc is not None:
                cc.assigned_truck_id = truck.id
    db.commit()
    db.refresh(d)
    return d


def queue_items(db: Session) -> list[dict]:
    """Toplama kuyruğu: QR ihbarları (en yeni ihbar 1. sırada) → ardından sarı konteynerler."""
    urgent = db.scalars(select(Container).where(Container.status == C_FULL_URGENT)).all()
    urgent.sort(key=lambda c: c.reported_at or datetime.min, reverse=True)
    warn = db.scalars(select(Container).where(Container.status == C_WARNING)).all()
    warn.sort(key=lambda c: c.fill_level, reverse=True)
    trucks = {t.id: t for t in db.scalars(select(Truck)).all()}
    out = []
    for i, c in enumerate(urgent + warn, start=1):
        t = trucks.get(c.assigned_truck_id) if c.assigned_truck_id else None
        out.append({"position": i, "code": c.code, "neighborhood": c.neighborhood, "street": c.street,
                    "status": c.status, "fill_level": c.fill_level, "reported_at": iso(c.reported_at),
                    "report_count": c.report_count, "truck_plate": t.plate if t else None,
                    "truck_code": t.code if t else None})
    return out


def dispatch_out(db: Session, d: DispatchLog, now: datetime, with_geometry: bool = True) -> DispatchOut:
    truck = db.get(Truck, d.truck_id)
    c = db.get(Container, d.container_id)
    elapsed, frac = elapsed_frac(d, now)
    if not SIM_STATE["on"]:  # gerçek modda ilerleme = onaylanan son durak
        frac = max([st["frac"] for st in load_stops(d) if st.get("served")] or [0.0])
    if d.status != D_ACTIVE:
        frac = 1.0
    return DispatchOut(
        id=d.id, truck_id=d.truck_id, truck_plate=truck.plate if truck else "?",
        container_code=c.code if c else "?", trigger=d.trigger, status=d.status,
        routing_source=d.routing_source, distance_m=round(d.distance_m, 1), duration_s=round(d.duration_s, 1),
        anim_duration_s=round(d.anim_duration_s, 2), started_at=d.started_at, completed_at=d.completed_at,
        elapsed_s=round(elapsed, 2), progress=round(frac, 4),
        geometry=[list(p) for p in load_geometry(d)] if with_geometry else [],
        stops=[StopOut(**{k: v for k, v in s.items() if k in StopOut.model_fields}) for s in load_stops(d)],
        note=d.note)


def report_full(db: Session, code: str, trigger: str) -> ReportResult:
    with ENGINE_LOCK:
        advance_simulation(db)
        c = db.scalar(select(Container).where(Container.code == code.upper()))
        if c is None:
            raise HTTPException(404, "Konteyner bulunamadı")
        now = utcnow()
        already = c.status == C_FULL_URGENT and _active_dispatch_with(db, c.code) is not None
        c.report_count += 1
        if already:
            d = _active_dispatch_with(db, c.code)
            db.commit()
        else:
            c.status, c.fill_level, c.reported_at = C_FULL_URGENT, 100, now
            db.commit()
            d = dispatch_for(db, c, trigger)
        queue = queue_items(db)
        pos = next((q["position"] for q in queue if q["code"] == c.code), 1)
        pub = PublicContainerOut(code=c.code, neighborhood=c.neighborhood, street=c.street, lat=c.lat, lon=c.lon,
                                 status=c.status, fill_level=c.fill_level)
        if d is None:
            return ReportResult(ok=True, message="İhbarınız alındı. Konteyner 1. sıraya alındı; ilk boşalan kamyon yönlendirilecek.",
                                container=pub, queue_position=pos, already_reported=already)
        truck = db.get(Truck, d.truck_id)
        stops = load_stops(d)
        stop = next((s for s in stops if s["code"] == c.code), None)
        _, frac = elapsed_frac(d, now)
        remain_frac = max(0.0, (stop["frac"] if stop else 1.0) - frac)
        eta_min = d.duration_s * remain_frac / 60.0
        msg = ("Bu konteyner için zaten bir kamyon yolda. Teşekkürler!" if already
               else "Teşekkürler! Konteyner acil toplama kuyruğunda 1. sıraya alındı ve en yakın kamyon yönlendirildi.")
        return ReportResult(ok=True, message=msg, container=pub, queue_position=pos, truck_plate=truck.plate,
                            distance_km=round(d.distance_m * remain_frac / 1000.0, 2), eta_min=round(eta_min, 1),
                            already_reported=already)


def compute_kpis(db: Session) -> dict:
    trucks = db.scalars(select(Truck)).all()
    containers = db.scalars(select(Container)).all()
    n = len(trucks) or 1
    return {
        "trucks_total": len(trucks),
        "trucks_available": sum(t.status == T_AVAILABLE for t in trucks),
        "trucks_en_route": sum(t.status == T_EN_ROUTE for t in trucks),
        "trucks_out": sum(t.status == T_OUT_OF_SERVICE for t in trucks),
        "fleet_load_avg": round(sum(t.load_pct for t in trucks) / n, 1),
        "containers_total": len(containers),
        "containers_normal": sum(c.status == C_NORMAL for c in containers),
        "containers_warning": sum(c.status == C_WARNING for c in containers),
        "containers_urgent": sum(c.status == C_FULL_URGENT for c in containers),
        "dispatches_completed": db.query(DispatchLog).filter(DispatchLog.status == D_COMPLETED).count(),
        "db_backend": db_backend_name(),
        "simulation_mode": SIM_STATE["on"],
        "reset_requests": db.query(StaffUser).filter(StaffUser.reset_requested_at.is_not(None)).count(),
    }


# ================================================================ seed
# Buca Belediyesi'nin açıkladığı filo: 49 mıntıkada 25 çöp toplama aracı (3 vardiya).
# Plakalar temsilidir; yönetici "Filo & Personel" sayfasından gerçek plakaları girer, araç ekler/çıkarır.
FLEET_SIZE_DEFAULT = int(os.getenv("FLEET_SIZE", "25"))
TRUCK_SEED = [(f"KMY-{i:02d}", f"35 BUC {100 + i}", "", 0.0) for i in range(1, FLEET_SIZE_DEFAULT + 1)]


def seed_operations(db: Session) -> None:
    from app.services.overpass import DEPOT

    depot = db.scalar(select(Depot).limit(1))
    if depot is None:
        depot = Depot(**DEPOT)
        db.add(depot)
        db.commit()
    if db.scalar(select(Truck).limit(1)) is None:
        for code, plate, driver, load in TRUCK_SEED:
            db.add(Truck(code=code, plate=plate, driver=driver, lat=depot.lat, lon=depot.lon,
                         status=T_AVAILABLE, load_pct=load))
        db.commit()
    if db.scalar(select(Container).limit(1)) is None:
        items = load_buca_containers()
        for it in items:
            db.add(Container(code=it["code"], neighborhood=it["neighborhood"], street=it["street"][:200],
                             lat=it["lat"], lon=it["lon"], waste_type=it["waste_type"], source=it["source"],
                             osm_id=it["osm_id"], fill_level=it["fill_level"],
                             status=status_for_fill(it["fill_level"])))
        db.commit()
        log.info("%d konteyner yüklendi (kaynak: %s)", len(items), {i["source"] for i in items})


def reset_demo(db: Session) -> None:
    with ENGINE_LOCK:
        now = utcnow()
        depot = get_depot(db)
        for d in db.scalars(select(DispatchLog).where(DispatchLog.status == D_ACTIVE)).all():
            d.status, d.completed_at, d.note = D_COMPLETED, now, "Demo sıfırlandı"
        loads = {code: load for code, _, _, load in TRUCK_SEED}
        for t in db.scalars(select(Truck)).all():
            if t.status != T_OUT_OF_SERVICE:  # bakımdaki araçlar yöneticinin kararıyla bakımda kalır
                t.status = T_AVAILABLE
            t.lat, t.lon, t.load_pct = depot.lat, depot.lon, loads.get(t.code, 0.0)
        seed_fill = [22, 48, 81, 35, 63, 18, 77, 41, 29, 86, 54, 33, 69, 25, 79, 44, 58, 37]
        for c in db.scalars(select(Container).order_by(Container.code)).all():
            try:
                idx = int(c.code.split("-")[-1]) - 1
            except ValueError:
                idx = 0
            c.fill_level = seed_fill[idx % len(seed_fill)]
            c.status, c.reported_at, c.assigned_truck_id = status_for_fill(c.fill_level), None, None
        db.commit()


# ================================================================ PUBLIC (kayıtsız vatandaş)
@public_router.get("/api/qr/{container_code}", response_model=PublicContainerOut)
def public_container(container_code: str, db: Session = Depends(get_db)):
    advance_simulation(db)
    c = db.scalar(select(Container).where(Container.code == container_code.upper()))
    if c is None:
        raise HTTPException(404, "Konteyner bulunamadı")
    return PublicContainerOut(code=c.code, neighborhood=c.neighborhood, street=c.street, lat=c.lat, lon=c.lon,
                              status=c.status, fill_level=c.fill_level)


@public_router.post("/api/qr/{container_code}/report-full", response_model=ReportResult)
def citizen_report_full(container_code: str, request: Request, db: Session = Depends(get_db)):
    ratelimit.hit(f"qr:{ratelimit.client_ip(request)}", ratelimit.QR_LIMIT,
                  message="Kısa sürede çok fazla bildirim gönderildi")
    return report_full(db, container_code, "QR_REPORT")


# ================================================================ SENSÖR (ileride konteynere takılacak doluluk sensörü)
SENSOR_API_KEY = os.getenv("SENSOR_API_KEY", "").strip()
SENSOR_URGENT_THRESHOLD = int(os.getenv("SENSOR_URGENT_THRESHOLD", "95"))


@public_router.post("/api/sensors/{container_code}/fill", tags=["Sensör"])
def sensor_fill(container_code: str, body: SensorIn, request: Request, db: Session = Depends(get_db)):
    """Doluluk sensörü veri gönderir. Başlık: X-Sensor-Key. %95 ve üstü otomatik acil ihbar oluşturur."""
    if not SENSOR_API_KEY:
        raise HTTPException(503, "Sensör bağlantısı kapalı (SENSOR_API_KEY tanımlı değil)")
    if not secrets.compare_digest(request.headers.get("x-sensor-key", ""), SENSOR_API_KEY):
        raise HTTPException(401, "Sensör anahtarı hatalı")
    with ENGINE_LOCK:
        advance_simulation(db)
        c = db.scalar(select(Container).where(Container.code == container_code.upper()))
        if c is None:
            raise HTTPException(404, "Konteyner bulunamadı")
        if body.fill_level >= SENSOR_URGENT_THRESHOLD and c.status != C_FULL_URGENT:
            r = report_full(db, c.code, "SENSOR")
            return {"ok": True, "status": C_FULL_URGENT, "dispatched": r.truck_plate}
        if c.status != C_FULL_URGENT:
            c.fill_level = body.fill_level
            c.status = status_for_fill(body.fill_level)
        db.commit()
        return {"ok": True, "status": c.status, "fill_level": c.fill_level}


@public_router.get("/api/qr-base")
def qr_base(request: Request):
    """QR kodlarının hangi adresi açacağını gösterir (panelde bilgi bandı için)."""
    base = public_base_url(request)
    host = (urlsplit(base).hostname or "").lower()
    if os.getenv("PUBLIC_BASE_URL", "").strip():
        mode = "public"
    elif host in LOOPBACK_HOSTS:
        mode = "loopback"
    elif host.startswith(("192.168.", "10.", "172.")):
        mode = "lan"
    else:
        mode = "public"
    return {"base_url": base, "mode": mode}


@public_router.get("/api/containers/{container_code}/qr-image",
                   responses={200: {"content": {"image/png": {}}}}, response_class=Response)
def container_qr_image(container_code: str, request: Request, download: bool = False,
                       db: Session = Depends(get_db)):
    """Her konteynere özel PNG QR: içerik = {canlı adres}/qr/{container_code}."""
    code = container_code.upper()
    if db.scalar(select(Container.id).where(Container.code == code)) is None:
        raise HTTPException(404, "Konteyner bulunamadı")
    url = f"{public_base_url(request)}qr/{code}"
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=3)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0b3d2e", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    headers = {"Cache-Control": "no-cache", "X-QR-Target": url}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{code}-qr.png"'
    return Response(content=buf.getvalue(), media_type="image/png", headers=headers)


# ================================================================ PERSONEL (JWT korumalı)
@router.get("/state", response_model=StateOut)
def live_state(db: Session = Depends(get_db)):
    advance_simulation(db)
    now = utcnow()
    depot = db.scalar(select(Depot).limit(1))
    actives = db.scalars(select(DispatchLog).where(DispatchLog.status == D_ACTIVE)).all()
    recent = db.scalars(select(DispatchLog).where(DispatchLog.status != D_ACTIVE)
                        .order_by(DispatchLog.id.desc()).limit(8)).all()
    return StateOut(
        server_time=now,
        depot=DepotOut.model_validate(depot) if depot else None,
        containers=[ContainerOut.model_validate(c) for c in db.scalars(select(Container).order_by(Container.code)).all()],
        trucks=[TruckOut.model_validate(t) for t in db.scalars(select(Truck).order_by(Truck.code)).all()],
        dispatches=[dispatch_out(db, d, now) for d in actives] + [dispatch_out(db, d, now, False) for d in recent],
        queue=queue_items(db),
        kpis=compute_kpis(db),
    )


@router.get("/containers", response_model=list[ContainerOut])
def list_containers(db: Session = Depends(get_db)):
    advance_simulation(db)
    return db.scalars(select(Container).order_by(Container.code)).all()


@router.get("/trucks", response_model=list[TruckOut])
def list_trucks(db: Session = Depends(get_db)):
    advance_simulation(db)
    return db.scalars(select(Truck).order_by(Truck.code)).all()


@router.get("/depot", response_model=DepotOut)
def read_depot(db: Session = Depends(get_db)):
    return get_depot(db)


@router.get("/queue")
def read_queue(db: Session = Depends(get_db)):
    advance_simulation(db)
    return queue_items(db)


@router.get("/dispatches", response_model=list[DispatchOut])
def list_dispatches(limit: int = Query(30, ge=1, le=200), db: Session = Depends(get_db)):
    advance_simulation(db)
    now = utcnow()
    rows = db.scalars(select(DispatchLog).order_by(DispatchLog.id.desc()).limit(limit)).all()
    return [dispatch_out(db, d, now, with_geometry=False) for d in rows]


@router.post("/simulate/random-report", response_model=ReportResult)
def simulate_random_report(db: Session = Depends(get_db), _: StaffUser = Depends(require_admin)):
    advance_simulation(db)
    pool = db.scalars(select(Container).where(Container.status != C_FULL_URGENT)).all()
    if not pool:
        raise HTTPException(409, "Tüm konteynerler zaten acil durumda")
    return report_full(db, random.choice(pool).code, "SIMULATION")


@router.post("/simulate/reset")
def simulate_reset(db: Session = Depends(get_db), _: StaffUser = Depends(require_admin)):
    reset_demo(db)
    return {"ok": True, "message": "Demo başlangıç durumuna döndürüldü"}


@router.get("/staff", response_model=list[StaffOut])
def list_staff(db: Session = Depends(get_db), _: StaffUser = Depends(require_admin)):
    return db.scalars(select(StaffUser).order_by(StaffUser.created_at)).all()


# ================================================================ sürücü (personel) görünümü
@router.get("/driver/me")
def driver_me(db: Session = Depends(get_db), user: StaffUser = Depends(get_current_staff)):
    """Giriş yapan sürücünün kamyonu, aktif görevi ve bildirim geçmişi."""
    advance_simulation(db)
    now = utcnow()
    truck = db.get(Truck, user.truck_id) if user.truck_id else None
    if truck is None:
        return {"truck": None, "active": None, "notifications": []}
    active = db.scalar(select(DispatchLog).where(DispatchLog.truck_id == truck.id, DispatchLog.status == D_ACTIVE)
                       .order_by(DispatchLog.id.desc()))
    recent = db.scalars(select(DispatchLog).where(DispatchLog.truck_id == truck.id)
                        .order_by(DispatchLog.id.desc()).limit(15)).all()
    notes = []
    for d in recent:
        c = db.get(Container, d.container_id)
        stops = load_stops(d)
        notes.append({
            "dispatch_id": d.id, "time": iso(d.started_at), "status": d.status,
            "container_code": c.code if c else "?", "neighborhood": c.neighborhood if c else "",
            "street": c.street if c else "", "lat": c.lat if c else None, "lon": c.lon if c else None,
            "trigger": d.trigger, "stops": len([x for x in stops if x["type"] == "container"]),
            "distance_km": round(d.distance_m / 1000, 2), "duration_min": round(d.duration_s / 60, 1),
        })
    return {"truck": TruckOut.model_validate(truck).model_dump(),
            "active": dispatch_out(db, active, now).model_dump(mode="json") if active else None,
            "notifications": notes}


def _driver_truck(db: Session, user: StaffUser) -> Truck:
    truck = db.get(Truck, user.truck_id) if user.truck_id else None
    if truck is None:
        raise HTTPException(409, "Size atanmış bir kamyon yok")
    return truck


@router.post("/driver/location")
def driver_location(body: LocationIn, db: Session = Depends(get_db), user: StaffUser = Depends(get_current_staff)):
    """Sürücünün telefonundan gelen anlık konum (gerçek modda kamyonun haritadaki yeri budur)."""
    truck = _driver_truck(db, user)
    if not SIM_STATE["on"]:
        truck.lat, truck.lon = body.lat, body.lon
        db.commit()
    return {"ok": True, "applied": not SIM_STATE["on"]}


@router.post("/driver/stop-done")
def driver_stop_done(body: StopDoneIn, db: Session = Depends(get_db), user: StaffUser = Depends(get_current_staff)):
    """Sürücü onayı: konteyneri boşalttım / tesiste yükü boşalttım."""
    with ENGINE_LOCK:
        advance_simulation(db)
        truck = _driver_truck(db, user)
        d = db.scalar(select(DispatchLog).where(DispatchLog.truck_id == truck.id, DispatchLog.status == D_ACTIVE)
                      .order_by(DispatchLog.id.desc()))
        if d is None:
            raise HTTPException(409, "Aktif göreviniz yok")
        now = utcnow()
        stops = load_stops(d)
        code = body.code.upper()
        stop = next((x for x in stops if x["code"] == code and not x.get("served")), None)
        if stop is None:
            raise HTTPException(404, "Bu durak görevde yok veya zaten tamamlandı")
        if stop["type"] == "depot":
            if any(x["type"] == "container" and not x.get("served") for x in stops):
                raise HTTPException(409, "Önce rotadaki konteynerleri boşaltın")
            stop["served"] = True
            depot = get_depot(db)
            d.status, d.completed_at = D_COMPLETED, now
            truck.status, truck.load_pct = T_AVAILABLE, 0.0
            truck.lat, truck.lon = depot.lat, depot.lon
            msg = "Yük boşaltıldı, kamyon müsait"
        else:
            _serve_container(db, truck, stop["code"], now)
            stop["served"] = True
            if not SIM_STATE["on"]:
                truck.lat, truck.lon = stop["lat"], stop["lon"]
            msg = f"{stop['code']} boşaltıldı"
        d.stops_json = json.dumps(stops, ensure_ascii=False)
        db.commit()
        return {"ok": True, "message": msg}


# ================================================================ filo ve konteyner yönetimi (yönetici)
def sync_truck_drivers(db: Session) -> None:
    """Kamyon kartlarındaki sürücü adını, o kamyona atanmış etkin personelden günceller."""
    names: dict[int, list[str]] = {}
    for u in db.scalars(select(StaffUser).where(StaffUser.truck_id.is_not(None), StaffUser.is_active.is_(True))).all():
        names.setdefault(u.truck_id, []).append(u.full_name)
    for t in db.scalars(select(Truck)).all():
        t.driver = ", ".join(names.get(t.id, []))[:120]


@router.post("/trucks", response_model=TruckOut, status_code=201)
def add_truck(body: TruckCreate, db: Session = Depends(get_db), _: StaffUser = Depends(require_admin)):
    plate = " ".join(body.plate.upper().split())
    if db.scalar(select(Truck).where(Truck.plate == plate)):
        raise HTTPException(409, "Bu plakada bir araç zaten kayıtlı")
    nums = [int(t.code.split("-")[-1]) for t in db.scalars(select(Truck)).all() if t.code.split("-")[-1].isdigit()]
    depot = get_depot(db)
    truck = Truck(code=f"KMY-{(max(nums) if nums else 0) + 1:02d}", plate=plate, driver="", lat=depot.lat,
                  lon=depot.lon, status=T_AVAILABLE, load_pct=0.0, capacity_kg=body.capacity_kg)
    db.add(truck)
    db.commit()
    db.refresh(truck)
    return truck


@router.patch("/trucks/{truck_id}", response_model=TruckOut)
def edit_truck(truck_id: int, body: TruckUpdate, db: Session = Depends(get_db), _: StaffUser = Depends(require_admin)):
    with ENGINE_LOCK:
        advance_simulation(db)
        truck = db.get(Truck, truck_id)
        if truck is None:
            raise HTTPException(404, "Kamyon bulunamadı")
        if body.plate is not None:
            plate = " ".join(body.plate.upper().split())
            other = db.scalar(select(Truck).where(Truck.plate == plate, Truck.id != truck.id))
            if other:
                raise HTTPException(409, "Bu plakada bir araç zaten kayıtlı")
            truck.plate = plate
        if body.capacity_kg is not None:
            truck.capacity_kg = body.capacity_kg
        if body.in_service is not None:
            if not body.in_service:
                if truck.status == T_EN_ROUTE:
                    raise HTTPException(409, "Görevdeki araç bakıma alınamaz; görev bitince tekrar deneyin")
                truck.status = T_OUT_OF_SERVICE
            elif truck.status == T_OUT_OF_SERVICE:
                depot = get_depot(db)
                truck.status, truck.lat, truck.lon, truck.load_pct = T_AVAILABLE, depot.lat, depot.lon, 0.0
        db.commit()
        db.refresh(truck)
        return truck


@router.post("/containers", response_model=ContainerOut, status_code=201)
def add_container(body: ContainerCreate, db: Session = Depends(get_db), _: StaffUser = Depends(require_admin)):
    from app.services.overpass import BUCA_BBOX
    s_, w_, n_, e_ = BUCA_BBOX
    if not (s_ <= body.lat <= n_ and w_ <= body.lon <= e_):
        raise HTTPException(422, "Konum Buca sınırları dışında görünüyor")
    nums = [int(c.code.split("-")[-1]) for c in db.scalars(select(Container)).all() if c.code.split("-")[-1].isdigit()]
    c = Container(code=f"BUCA-{(max(nums) if nums else 0) + 1:03d}", neighborhood=body.neighborhood.strip(),
                  street=body.street.strip(), lat=body.lat, lon=body.lon, waste_type="waste_disposal",
                  source="manual", fill_level=0, status=C_NORMAL)
    db.add(c)
    db.commit()
    db.refresh(c)
    return c


@router.delete("/containers/{container_code}")
def delete_container(container_code: str, db: Session = Depends(get_db), _: StaffUser = Depends(require_admin)):
    c = db.scalar(select(Container).where(Container.code == container_code.upper()))
    if c is None:
        raise HTTPException(404, "Konteyner bulunamadı")
    if db.scalar(select(DispatchLog.id).where(DispatchLog.container_id == c.id).limit(1)) is not None or \
            _active_dispatch_with(db, c.code) is not None:
        raise HTTPException(409, "Görev geçmişi olan konteyner silinemez (kayıt bütünlüğü için)")
    db.delete(c)
    db.commit()
    return {"ok": True, "message": f"{c.code} kaldırıldı"}


# ================================================================ resmi değerler (yalnız yönetici değiştirir)
SETTING_DEFAULTS: dict[str, float] = {
    "fuel_price": 87.20, "fleet_size": 25, "baseline_km_per_truck_day": 110.0, "consumption_l_per_100km": 55.0,
    "working_days_month": 30, "saas_fee_per_truck_month": 4500.0, "qr_fee_per_container_month": 12.0,
    "district_containers": 4000, "usd_try": 51.0, "hosting_usd_month": 7.0, "database_usd_month": 25.0,
    "osrm_usd_month": 25.0, "ai_tools_usd_month": 0.0, "dev_hours": 420.0, "dev_rate_tl": 500.0,
    "simulation_mode": int(SIM_STATE["on"]),
}
INT_SETTINGS = {"fleet_size", "working_days_month", "district_containers", "simulation_mode"}
POSITIVE_SETTINGS = {"fuel_price", "fleet_size", "baseline_km_per_truck_day", "consumption_l_per_100km",
                     "working_days_month", "usd_try"}


def load_settings(db: Session) -> dict:
    values = dict(SETTING_DEFAULTS)
    for row in db.scalars(select(AppSetting)).all():
        if row.key in values:
            try:
                values[row.key] = float(row.value)
            except ValueError:
                pass
    for k in INT_SETTINGS:
        values[k] = int(values[k])
    return values


@router.get("/settings")
def read_settings(db: Session = Depends(get_db)):
    rows = db.scalars(select(AppSetting)).all()
    last = max(rows, key=lambda r: r.updated_at) if rows else None
    return {"values": load_settings(db), "defaults": SETTING_DEFAULTS,
            "updated_at": iso(last.updated_at) if last else None,
            "updated_by": last.updated_by if last else None}


@router.put("/settings")
def save_settings(body: SettingsIn, db: Session = Depends(get_db), admin: StaffUser = Depends(require_admin)):
    for key, val in body.values.items():
        if key not in SETTING_DEFAULTS:
            raise HTTPException(422, f"Bilinmeyen ayar: {key}")
        if val < 0 or (key in POSITIVE_SETTINGS and val <= 0):
            raise HTTPException(422, f"Geçersiz değer: {key}")
        if key == "working_days_month" and val > 31:
            raise HTTPException(422, "Çalışma günü en fazla 31 olabilir")
        if key == "simulation_mode" and val not in (0, 1):
            raise HTTPException(422, "simulation_mode 0 veya 1 olmalı")
    for key, val in body.values.items():
        text = str(int(val)) if key in INT_SETTINGS else str(round(val, 4))
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=text, updated_by=admin.full_name))
        else:
            row.value, row.updated_by, row.updated_at = text, admin.full_name, utcnow()
    db.commit()
    refresh_sim_mode(db)
    return read_settings(db)


def _temp_password(n: int = 10) -> str:
    alphabet = "".join(ch for ch in string.ascii_letters + string.digits if ch not in "0O1lI")
    while True:
        pwd = "".join(secrets.choice(alphabet) for _ in range(n))
        if any(ch.isdigit() for ch in pwd) and any(ch.isalpha() for ch in pwd):
            return pwd


@router.post("/staff/{staff_id}/reset-password", response_model=TempPasswordOut)
def reset_staff_password(staff_id: int, db: Session = Depends(get_db), admin: StaffUser = Depends(require_admin)):
    """Yönetici, şifresini unutan personele tek kullanımlık geçici şifre üretir."""
    user = db.get(StaffUser, staff_id)
    if user is None:
        raise HTTPException(404, "Personel bulunamadı")
    if user.id == admin.id:
        raise HTTPException(400, "Kendi şifrenizi 'Şifremi değiştir' bölümünden değiştirin")
    temp = _temp_password()
    user.hashed_password = hash_password(temp)
    user.must_change_password = True
    user.reset_requested_at = None
    db.commit()
    return TempPasswordOut(staff_id=user.id, email=user.email, temporary_password=temp,
                           message="Geçici şifreyi personele iletin. İlk girişte kendi şifresini belirleyecek.")


@router.patch("/staff/{staff_id}", response_model=StaffOut)
def update_staff(staff_id: int, body: StaffUpdate, db: Session = Depends(get_db),
                 admin: StaffUser = Depends(require_admin)):
    user = db.get(StaffUser, staff_id)
    if user is None:
        raise HTTPException(404, "Personel bulunamadı")
    if user.id == admin.id:
        raise HTTPException(400, "Kendi rolünüzü veya durumunuzu değiştiremezsiniz")
    if body.role is not None:
        if body.role not in ("admin", "operator"):
            raise HTTPException(422, "Rol 'admin' veya 'operator' olmalı")
        user.role = body.role
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.truck_id is not None:
        if body.truck_id == 0:
            user.truck_id = None
        elif db.get(Truck, body.truck_id) is None:
            raise HTTPException(404, "Kamyon bulunamadı")
        else:
            user.truck_id = body.truck_id
    db.flush()
    sync_truck_drivers(db)
    db.commit()
    db.refresh(user)
    return user


@router.get("/analytics/savings")
def savings(
    fuel_price: float | None = Query(None, gt=0, description="İzmir motorin fiyatı (TL/L) — 8 Aralık 2026: 87,20"),
    fleet_size: int | None = Query(None, ge=1, le=1000, description="Buca geneli çöp kamyonu sayısı"),
    baseline_km_per_truck_day: float | None = Query(None, gt=0, description="Statik toplamada kamyon başına günlük km"),
    consumption_l_per_100km: float | None = Query(None, gt=0, description="Çöp kamyonu yakıt tüketimi (L/100 km)"),
    working_days_month: int | None = Query(None, ge=1, le=31),
    saas_fee_per_truck_month: float | None = Query(None, ge=0, description="B2G abonelik: kamyon başına aylık (TL)"),
    qr_fee_per_container_month: float | None = Query(None, ge=0, description="B2G abonelik: QR konteyner başına aylık (TL)"),
    district_containers: int | None = Query(None, ge=0, description="Tam yaygınlaştırmada konteyner sayısı"),
    usd_try: float | None = Query(None, gt=0, description="USD/TRY kuru (Aralık 2026 ~51)"),
    hosting_usd_month: float | None = Query(None, ge=0, description="Render Starter web servisi ($/ay)"),
    database_usd_month: float | None = Query(None, ge=0, description="Supabase Pro ($/ay); Neon Launch kullanıma göre"),
    osrm_usd_month: float | None = Query(None, ge=0, description="Üretim: kendi OSRM sunucusu (Render Standard 2 GB, $/ay)"),
    ai_tools_usd_month: float | None = Query(None, ge=0, description="Ekibin yapay zeka araç abonelikleri ($/ay)"),
    dev_hours: float | None = Query(None, ge=0, description="Toplam geliştirme adam-saati (3 kişi × 14 hafta × 10 saat)"),
    dev_rate_tl: float | None = Query(None, ge=0, description="Geliştirme saat ücreti varsayımı (TL)"),
    db: Session = Depends(get_db),
    _: StaffUser = Depends(require_admin),
):
    """Pilotta ölçülen rota kısalma oranı × filo parametreleri → TL / litre / CO2 tasarrufu.

    Parametre verilmezse yöneticinin kaydettiği resmi değerler kullanılır. Parametre vermek yalnızca
    önizleme içindir; hiçbir şey kaydedilmez.
    """
    cfg = load_settings(db)
    fuel_price = cfg["fuel_price"] if fuel_price is None else fuel_price
    fleet_size = cfg["fleet_size"] if fleet_size is None else fleet_size
    baseline_km_per_truck_day = cfg["baseline_km_per_truck_day"] if baseline_km_per_truck_day is None else baseline_km_per_truck_day
    consumption_l_per_100km = cfg["consumption_l_per_100km"] if consumption_l_per_100km is None else consumption_l_per_100km
    working_days_month = cfg["working_days_month"] if working_days_month is None else working_days_month
    saas_fee_per_truck_month = cfg["saas_fee_per_truck_month"] if saas_fee_per_truck_month is None else saas_fee_per_truck_month
    qr_fee_per_container_month = cfg["qr_fee_per_container_month"] if qr_fee_per_container_month is None else qr_fee_per_container_month
    district_containers = cfg["district_containers"] if district_containers is None else district_containers
    usd_try = cfg["usd_try"] if usd_try is None else usd_try
    hosting_usd_month = cfg["hosting_usd_month"] if hosting_usd_month is None else hosting_usd_month
    database_usd_month = cfg["database_usd_month"] if database_usd_month is None else database_usd_month
    osrm_usd_month = cfg["osrm_usd_month"] if osrm_usd_month is None else osrm_usd_month
    ai_tools_usd_month = cfg["ai_tools_usd_month"] if ai_tools_usd_month is None else ai_tools_usd_month
    dev_hours = cfg["dev_hours"] if dev_hours is None else dev_hours
    dev_rate_tl = cfg["dev_rate_tl"] if dev_rate_tl is None else dev_rate_tl
    depot = get_depot(db)
    containers = db.scalars(select(Container).order_by(Container.code)).all()
    pts_all = [(depot.lat, depot.lon)] + [(c.lat, c.lon) for c in containers]
    needing = [c for c in containers if c.status in (C_WARNING, C_FULL_URGENT) or c.fill_level >= WARNING_THRESHOLD]
    if len(needing) < 3:  # sahada her turda konteynerlerin ~1/3'ü eşik üstündedir
        needing = sorted(containers, key=lambda c: c.fill_level, reverse=True)[: max(3, len(containers) // 3)]
    pts_dyn = [(depot.lat, depot.lon)] + [(c.lat, c.lon) for c in needing]

    static_km = routing.tour_length(pts_all, optimize=False) / 1000.0
    dynamic_km = routing.tour_length(pts_dyn, optimize=True) / 1000.0
    ratio = 0.0 if static_km <= 0 else max(0.0, min(0.9, 1 - dynamic_km / static_km))

    co2_per_l = 2.68  # kg CO2 / L dizel
    day_km_static = fleet_size * baseline_km_per_truck_day
    day_km_dyn = day_km_static * (1 - ratio)
    day_l_saved = (day_km_static - day_km_dyn) * consumption_l_per_100km / 100.0
    day_tl = day_l_saved * fuel_price

    def per(mult: int) -> dict:
        return {"km_saved": round((day_km_static - day_km_dyn) * mult, 1),
                "liters_saved": round(day_l_saved * mult, 1),
                "tl_saved": round(day_tl * mult, 2),
                "co2_kg_saved": round(day_l_saved * co2_per_l * mult, 1)}

    saas_month = fleet_size * saas_fee_per_truck_month + district_containers * qr_fee_per_container_month
    month_saving = day_tl * working_days_month
    year_saving = day_tl * working_days_month * 12
    # ---- EcoRoute işletme giderleri (sağlayıcı tarafı) ----
    infra_usd = hosting_usd_month + database_usd_month + osrm_usd_month + ai_tools_usd_month
    infra_tl_month = infra_usd * usd_try
    dev_tl = dev_hours * dev_rate_tl
    operator_profit_month = saas_month - infra_tl_month
    breakeven_months = (dev_tl / operator_profit_month) if operator_profit_month > 0 else None
    cost_lines = [
        {"item": "Sunucu barındırma (Render Starter web servisi)", "usd_month": hosting_usd_month},
        {"item": "Bulut veritabanı (Supabase Pro / Neon Launch)", "usd_month": database_usd_month},
        {"item": "Rota API: kendi OSRM sunucusu (üretim)", "usd_month": osrm_usd_month},
        {"item": "Overpass / OSM verisi (ilk yüklemede çekilip DB'de önbelleklenir)", "usd_month": 0.0},
        {"item": "Yapay zeka araçları (ekip abonelikleri)", "usd_month": ai_tools_usd_month},
    ]
    for c in cost_lines:
        c["tl_month"] = round(c["usd_month"] * usd_try, 2)
        c["tl_year"] = round(c["usd_month"] * usd_try * 12, 2)

    return {
        "costs": {"lines": cost_lines, "infra_usd_month": round(infra_usd, 2),
                  "infra_tl_month": round(infra_tl_month, 2), "infra_tl_year": round(infra_tl_month * 12, 2),
                  "dev_hours": dev_hours, "dev_rate_tl": dev_rate_tl, "dev_tl_one_time": round(dev_tl, 2),
                  "operator_profit_tl_month": round(operator_profit_month, 2),
                  "operator_profit_tl_year": round(operator_profit_month * 12, 2),
                  "breakeven_months": round(breakeven_months, 1) if breakeven_months is not None else None,
                  "usd_try": usd_try},
        "inputs": {"fuel_price": fuel_price, "fleet_size": fleet_size,
                   "baseline_km_per_truck_day": baseline_km_per_truck_day,
                   "consumption_l_per_100km": consumption_l_per_100km, "working_days_month": working_days_month,
                   "saas_fee_per_truck_month": saas_fee_per_truck_month,
                   "qr_fee_per_container_month": qr_fee_per_container_month,
                   "district_containers": district_containers, "co2_kg_per_l": co2_per_l},
        "pilot": {"static_route_km": round(static_km, 2), "dynamic_route_km": round(dynamic_km, 2),
                  "containers_static": len(containers), "containers_dynamic": len(needing),
                  "route_reduction_pct": round(ratio * 100, 1),
                  "method": "Statik: tüm konteynerler sabit sırayla; Dinamik: yalnız eşik üstü/QR ihbarlı konteynerler, en yakın komşu + 2-Opt"},
        "fleet_daily": {"km_static": round(day_km_static, 1), "km_dynamic": round(day_km_dyn, 1),
                        "liters_static": round(day_km_static * consumption_l_per_100km / 100, 1),
                        "liters_dynamic": round(day_km_dyn * consumption_l_per_100km / 100, 1),
                        "tl_static": round(day_km_static * consumption_l_per_100km / 100 * fuel_price, 2),
                        "tl_dynamic": round(day_km_dyn * consumption_l_per_100km / 100 * fuel_price, 2)},
        "savings": {"daily": per(1), "monthly": per(working_days_month), "yearly": per(working_days_month * 12)},
        "b2g": {"saas_monthly_tl": round(saas_month, 2), "saas_yearly_tl": round(saas_month * 12, 2),
                "municipality_net_monthly_tl": round(month_saving - saas_month, 2),
                "municipality_net_yearly_tl": round(year_saving - saas_month * 12, 2),
                "roi_multiple": round(year_saving / (saas_month * 12), 2) if saas_month > 0 else None},
    }
