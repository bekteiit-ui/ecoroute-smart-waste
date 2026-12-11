"""Rota servisleri: OSRM (gerçek sokak ağı) + 2-Opt sıralama optimizasyonu.

- OSRM /route  → kamyonun izleyeceği sokak geometrisi, mesafe ve süre
- OSRM /table  → duraklar arası gerçek yol mesafe matrisi (2-Opt'un girdisi)
- OSRM erişilemezse: haversine × yol katsayısı ile güvenli fallback (uygulama asla çökmez)

Tüm noktalar (lat, lon) tuple'ı olarak taşınır; OSRM'e lon,lat sırasıyla gönderilir.
"""
from __future__ import annotations

import logging
import math
import os
from dataclasses import dataclass, field

import httpx

log = logging.getLogger("ecoroute.routing")

OSRM_BASE_URL = os.getenv("OSRM_BASE_URL", "https://router.project-osrm.org").rstrip("/")
OSRM_TIMEOUT = float(os.getenv("OSRM_TIMEOUT", "8"))
ROAD_FACTOR = 1.35          # kuş uçuşu → şehir içi yol mesafesi katsayısı (fallback)
FALLBACK_SPEED_KMH = 22.0   # şehir içi çöp kamyonu ortalama hızı (fallback)
USER_AGENT = "EcoRoute-SmartWaste/1.0 (Buca pilot)"

Point = tuple[float, float]  # (lat, lon)


# ---------------------------------------------------------------- geometri
def haversine_m(a: Point, b: Point) -> float:
    r = 6371000.0
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(h)))


def road_estimate_m(a: Point, b: Point) -> float:
    return haversine_m(a, b) * ROAD_FACTOR


def cumulative_lengths(geometry: list[Point]) -> list[float]:
    cum = [0.0]
    for i in range(1, len(geometry)):
        cum.append(cum[-1] + haversine_m(geometry[i - 1], geometry[i]))
    return cum


def interpolate(geometry: list[Point], cum: list[float], frac: float) -> Point:
    """Rota üzerinde 0..1 oranındaki konumu döndürür."""
    if not geometry:
        raise ValueError("boş geometri")
    if len(geometry) == 1 or cum[-1] <= 0:
        return geometry[0]
    frac = max(0.0, min(1.0, frac))
    target = frac * cum[-1]
    lo, hi = 0, len(cum) - 1
    while lo < hi:  # ilk cum[i] >= target
        mid = (lo + hi) // 2
        if cum[mid] < target:
            lo = mid + 1
        else:
            hi = mid
    i = max(1, lo)
    seg = cum[i] - cum[i - 1]
    t = 0.0 if seg <= 0 else (target - cum[i - 1]) / seg
    a, b = geometry[i - 1], geometry[i]
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def heading_is_west(geometry: list[Point], cum: list[float], frac: float) -> bool:
    p1 = interpolate(geometry, cum, max(0.0, frac - 0.01))
    p2 = interpolate(geometry, cum, min(1.0, frac + 0.01))
    return p2[1] < p1[1]


# ---------------------------------------------------------------- OSRM
def _coords(points: list[Point]) -> str:
    return ";".join(f"{p[1]:.6f},{p[0]:.6f}" for p in points)


def osrm_route(points: list[Point]) -> dict | None:
    if len(points) < 2:
        return None
    url = f"{OSRM_BASE_URL}/route/v1/driving/{_coords(points)}"
    params = {"overview": "full", "geometries": "geojson", "steps": "false", "continue_straight": "false"}
    try:
        with httpx.Client(timeout=OSRM_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
        if data.get("code") != "Ok" or not data.get("routes"):
            log.warning("OSRM route yanıtı geçersiz: %s", data.get("code"))
            return None
        route = data["routes"][0]
        geometry = [(float(c[1]), float(c[0])) for c in route["geometry"]["coordinates"]]
        return {
            "geometry": geometry,
            "distance_m": float(route["distance"]),
            "duration_s": float(route["duration"]),
            "source": "osrm",
        }
    except Exception as exc:
        log.warning("OSRM route erişilemedi (%s) → fallback", exc)
        return None


def osrm_table(points: list[Point]) -> list[list[float]] | None:
    if len(points) < 2:
        return None
    url = f"{OSRM_BASE_URL}/table/v1/driving/{_coords(points)}"
    try:
        with httpx.Client(timeout=OSRM_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(url, params={"annotations": "distance"})
            resp.raise_for_status()
            data = resp.json()
        if data.get("code") != "Ok" or not data.get("distances"):
            return None
        matrix = data["distances"]
        # Ulaşılamayan çiftler null gelebilir → tahminle doldur
        for i, row in enumerate(matrix):
            for j, v in enumerate(row):
                if v is None:
                    row[j] = road_estimate_m(points[i], points[j])
        return matrix
    except Exception as exc:
        log.warning("OSRM table erişilemedi (%s) → haversine matrisi", exc)
        return None


def distance_matrix(points: list[Point], use_osrm: bool = True) -> tuple[list[list[float]], str]:
    if use_osrm:
        m = osrm_table(points)
        if m is not None:
            return m, "osrm"
    n = len(points)
    return [[0.0 if i == j else road_estimate_m(points[i], points[j]) for j in range(n)] for i in range(n)], "fallback"


def _densify(a: Point, b: Point, step_m: float = 40.0) -> list[Point]:
    n = max(1, int(haversine_m(a, b) / step_m))
    return [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n + 1)]


def fallback_route(points: list[Point]) -> dict:
    geometry: list[Point] = []
    dist = 0.0
    for a, b in zip(points, points[1:]):
        seg = _densify(a, b)
        geometry.extend(seg if not geometry else seg[1:])
        dist += road_estimate_m(a, b)
    return {
        "geometry": geometry or list(points),
        "distance_m": dist,
        "duration_s": dist / (FALLBACK_SPEED_KMH * 1000 / 3600),
        "source": "fallback",
    }


def route_through(points: list[Point]) -> dict:
    return osrm_route(points) or fallback_route(points)


# ---------------------------------------------------------------- 2-Opt
def path_cost(order: list[int], d: list[list[float]]) -> float:
    return sum(d[order[i]][order[i + 1]] for i in range(len(order) - 1))


def two_opt(order: list[int], d: list[list[float]], fixed_prefix: int = 1, fixed_suffix: int = 1,
            max_iter: int = 200) -> list[int]:
    """Açık yol 2-Opt: ilk `fixed_prefix` ve son `fixed_suffix` düğüm yerinde kalır.

    Örn. [kamyon, ACİL konteyner, x, y, z, tesis] → fixed_prefix=2, fixed_suffix=1:
    kamyon ve 1. sıradaki acil konteyner sabit, aradaki duraklar en kısa olacak şekilde sıralanır,
    rota boşaltma tesisinde biter. Asimetrik (OSRM) matrislerde de doğrudan maliyet karşılaştırır.
    """
    best = list(order)
    n = len(best)
    lo, hi = fixed_prefix, n - fixed_suffix  # [lo, hi) aralığı serbest
    if hi - lo < 2:
        return best
    best_cost = path_cost(best, d)
    improved, it = True, 0
    while improved and it < max_iter:
        improved, it = False, it + 1
        for i in range(lo, hi - 1):
            for k in range(i + 1, hi):
                cand = best[:i] + best[i:k + 1][::-1] + best[k + 1:]
                c = path_cost(cand, d)
                if c + 1e-6 < best_cost:
                    best, best_cost, improved = cand, c, True
    return best


def nearest_neighbor(start: int, nodes: list[int], d: list[list[float]]) -> list[int]:
    order, left, cur = [], list(nodes), start
    while left:
        nxt = min(left, key=lambda j: d[cur][j])
        order.append(nxt)
        left.remove(nxt)
        cur = nxt
    return order


# ---------------------------------------------------------------- dispatch planı
@dataclass
class Stop:
    type: str           # "container" | "depot"
    code: str
    name: str
    lat: float
    lon: float
    fill: int = 0
    frac: float = 0.0
    served: bool = False

    @property
    def point(self) -> Point:
        return (self.lat, self.lon)

    def as_dict(self) -> dict:
        return {"type": self.type, "code": self.code, "name": self.name, "lat": self.lat, "lon": self.lon,
                "fill": self.fill, "frac": round(self.frac, 5), "served": self.served}


@dataclass
class RoutePlan:
    stops: list[Stop]
    geometry: list[Point]
    distance_m: float
    duration_s: float
    source: str
    matrix_source: str
    extra: dict = field(default_factory=dict)


def assign_stop_fractions(geometry: list[Point], stops: list[Stop]) -> None:
    """Her durağın rota üzerindeki konum oranını (0..1) bulur — ileri yönlü en yakın nokta araması."""
    cum = cumulative_lengths(geometry)
    total = cum[-1] if cum else 0.0
    idx = 0
    for s in stops:
        best_i, best_d = idx, float("inf")
        for i in range(idx, len(geometry)):
            dd = haversine_m(geometry[i], s.point)
            if dd < best_d:
                best_i, best_d = i, dd
        idx = best_i
        s.frac = 0.0 if total <= 0 else cum[best_i] / total
    if stops:
        stops[-1].frac = 1.0


def plan_dispatch(start: Point, first: Stop, extras: list[Stop], depot: Stop, use_osrm: bool = True) -> RoutePlan:
    """Kamyon → 1. SIRA acil konteyner → (2-Opt ile sıralanmış ek duraklar) → Boşaltma Tesisi."""
    nodes = [start, first.point] + [s.point for s in extras] + [depot.point]
    d, msrc = distance_matrix(nodes, use_osrm=use_osrm and len(nodes) > 2)
    mid = list(range(2, 2 + len(extras)))
    order = [0, 1] + nearest_neighbor(1, mid, d) + [len(nodes) - 1]
    order = two_opt(order, d, fixed_prefix=2, fixed_suffix=1)
    ordered_extras = [extras[i - 2] for i in order[2:-1]]
    stops = [first] + ordered_extras + [depot]
    route = (osrm_route([start] + [s.point for s in stops]) if use_osrm else None) or \
        fallback_route([start] + [s.point for s in stops])
    assign_stop_fractions(route["geometry"], stops)
    return RoutePlan(stops=stops, geometry=route["geometry"], distance_m=route["distance_m"],
                     duration_s=route["duration_s"], source=route["source"], matrix_source=msrc)


def tour_length(points: list[Point], optimize: bool) -> float:
    """Depo → noktalar → depo turu uzunluğu (m). optimize=True: en yakın komşu + 2-Opt."""
    if len(points) < 2:
        return 0.0
    n = len(points)
    d = [[0.0 if i == j else road_estimate_m(points[i], points[j]) for j in range(n)] for i in range(n)]
    if optimize:
        order = [0] + nearest_neighbor(0, list(range(1, n)), d) + [0]
        order = two_opt(order, d, fixed_prefix=1, fixed_suffix=1)
    else:
        order = list(range(n)) + [0]
    return path_cost(order, d)
