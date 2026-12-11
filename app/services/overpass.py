"""OpenStreetMap Overpass API → Buca konteyner verisi.

İlk açılışta Buca ilçe sınırı içindeki waste_basket / waste_disposal / recycling noktaları çekilir.
Overpass zaman aşımına uğrar ya da boş dönerse Buca'nın gerçek mahalle/caddelerine ait
18 gerçekçi koordinat yüklenir. Her iki durumda da kodlar BUCA-001 … BUCA-018 olur.
"""
from __future__ import annotations

import logging
import math
import os

import httpx

from app.services.routing import haversine_m

log = logging.getLogger("ecoroute.overpass")

OVERPASS_URL = os.getenv("OVERPASS_URL", "https://overpass-api.de/api/interpreter")
OVERPASS_TIMEOUT = float(os.getenv("OVERPASS_TIMEOUT", "12"))
TARGET_COUNT = 18

BUCA_CENTER = (38.3887, 27.1750)
# Buca ilçesini kapsayan güvenli sınır kutusu (alan sorgusu başarısız olursa kullanılır)
BUCA_BBOX = (38.355, 27.130, 38.420, 27.235)  # güney, batı, kuzey, doğu

# Buca Katı Atık Transfer & Boşaltma Tesisi (pilot için temsili sabit konum; .env ile değiştirilebilir)
DEPOT = {
    "name": "Buca Belediyesi Temizlik İşleri Şantiyesi (Boşaltma)",
    "address": "Mustafa Kemal Mah., Buca / İzmir (konum yaklaşık, DEPOT_LAT/DEPOT_LON ile düzeltin)",
    "lat": float(os.getenv("DEPOT_LAT", "38.3712")),
    "lon": float(os.getenv("DEPOT_LON", "27.1655")),
}

# Overpass erişilemezse yüklenecek 18 gerçekçi Buca noktası (mahalle, sokak/cadde, lat, lon)
FALLBACK_CONTAINERS: list[tuple[str, str, float, float]] = [
    ("Şirinyer", "Şirinyer Parkı önü, Kasaplar Meydanı", 38.39610, 27.14830),
    ("Şirinyer", "Şirinyer Mah. Ankara Caddesi", 38.39280, 27.15290),
    ("Şirinyer", "Şirinyer İzBAN İstasyonu çıkışı", 38.39490, 27.15050),
    ("Forbes / Sevgi Yolu", "Buca Sevgi Yolu (Uğur Mumcu Cd.)", 38.38830, 27.16880),
    ("Forbes / Sevgi Yolu", "Forbes Köşkü, Gazi Caddesi", 38.38600, 27.17140),
    ("Tınaztepe Kampüs", "DEÜ Tınaztepe Yerleşkesi giriş kapısı", 38.36690, 27.20280),
    ("Tınaztepe Kampüs", "Tınaztepe Kampüs yurtlar bölgesi", 38.36420, 27.20710),
    ("Hasanağa Bahçesi", "Hasanağa Bahçesi ana giriş", 38.38440, 27.17360),
    ("Hasanağa Bahçesi", "Hasanağa Bahçesi, İnönü Caddesi yanı", 38.38320, 27.17620),
    ("Dokuzçeşmeler", "Dokuzçeşmeler Mah. Çamlık Caddesi", 38.37870, 27.17980),
    ("Dokuzçeşmeler", "Dokuzçeşmeler Pazar Yeri", 38.37650, 27.18310),
    ("Menderes Caddesi", "Menderes Caddesi, Buca Belediyesi yakını", 38.39010, 27.16290),
    ("Menderes Caddesi", "Menderes Caddesi, Çağdaş Pazar önü", 38.38730, 27.16010),
    ("Kozağaç", "Kozağaç Mah. Eşrefpaşa Caddesi", 38.37330, 27.18820),
    ("Kozağaç", "Kozağaç Parkı", 38.37080, 27.19260),
    ("Evka-1", "Evka-1 Toplu Konutları, 190 Sokak", 38.39790, 27.18050),
    ("Evka-1", "Evka-1 Semt Pazarı", 38.40020, 27.18420),
    ("Buca Merkez", "Buca Cumhuriyet Meydanı (pilot merkez)", 38.38870, 27.17500),
]

NEIGHBORHOOD_CENTROIDS: dict[str, tuple[float, float]] = {}
for _n, _s, _la, _lo in FALLBACK_CONTAINERS:
    NEIGHBORHOOD_CENTROIDS.setdefault(_n, (_la, _lo))


def nearest_neighborhood(lat: float, lon: float) -> str:
    return min(NEIGHBORHOOD_CENTROIDS, key=lambda n: haversine_m((lat, lon), NEIGHBORHOOD_CENTROIDS[n]))


def _query_area() -> str:
    return (
        "[out:json][timeout:25];"
        'area["name"="Buca"]["boundary"="administrative"]["admin_level"="6"]->.buca;'
        "("
        'node["amenity"~"^(waste_basket|waste_disposal|recycling)$"](area.buca);'
        ");out body 400;"
    )


def _query_bbox() -> str:
    s, w, n, e = BUCA_BBOX
    return (
        "[out:json][timeout:25];"
        f'(node["amenity"~"^(waste_basket|waste_disposal|recycling)$"]({s},{w},{n},{e}););out body 400;'
    )


def _spread_select(points: list[dict], k: int) -> list[dict]:
    """Haritaya dengeli dağılmış k nokta seçer (farthest-point sampling, Buca merkezinden başlayarak)."""
    if len(points) <= k:
        return points
    chosen = [min(points, key=lambda p: haversine_m(BUCA_CENTER, (p["lat"], p["lon"])))]
    rest = [p for p in points if p is not chosen[0]]
    while len(chosen) < k and rest:
        far = max(rest, key=lambda p: min(haversine_m((p["lat"], p["lon"]), (c["lat"], c["lon"])) for c in chosen))
        chosen.append(far)
        rest.remove(far)
    return chosen


def fetch_osm_containers() -> list[dict]:
    """Overpass'tan Buca konteynerlerini çeker. Hata/zaman aşımında boş liste döner."""
    if os.getenv("DISABLE_OVERPASS", "").lower() in {"1", "true", "yes"}:
        log.info("DISABLE_OVERPASS aktif → Overpass atlandı")
        return []
    headers = {"User-Agent": "EcoRoute-SmartWaste/1.0 (Buca pilot)"}
    elements: list[dict] = []
    for q in (_query_area(), _query_bbox()):
        try:
            with httpx.Client(timeout=OVERPASS_TIMEOUT, headers=headers) as client:
                resp = client.post(OVERPASS_URL, data={"data": q})
                resp.raise_for_status()
                elements = resp.json().get("elements", [])
            if elements:
                break
        except Exception as exc:
            log.warning("Overpass sorgusu başarısız (%s)", exc)
            elements = []
    s, w, n, e = BUCA_BBOX
    out: list[dict] = []
    seen: set[tuple[float, float]] = set()
    for el in elements:
        lat, lon = el.get("lat"), el.get("lon")
        if lat is None or lon is None or not (s <= lat <= n and w <= lon <= e):
            continue
        key = (round(lat, 4), round(lon, 4))  # ~10 m içinde mükerrerleri ele
        if key in seen:
            continue
        seen.add(key)
        tags = el.get("tags", {})
        hood = tags.get("addr:suburb") or tags.get("addr:neighbourhood") or nearest_neighborhood(lat, lon)
        street = tags.get("addr:street") or tags.get("name") or f"{hood} çevresi"
        out.append({
            "neighborhood": hood,
            "street": street if "OSM" in street else f"{street} (OSM #{el.get('id')})",
            "lat": float(lat),
            "lon": float(lon),
            "waste_type": tags.get("amenity", "waste_disposal"),
            "osm_id": str(el.get("id")),
            "source": "osm",
        })
    log.info("Overpass: Buca içinde %d nokta bulundu", len(out))
    return _spread_select(out, TARGET_COUNT)


def fallback_containers() -> list[dict]:
    return [
        {"neighborhood": n, "street": s, "lat": la, "lon": lo, "waste_type": "waste_disposal",
         "osm_id": None, "source": "fallback"}
        for n, s, la, lo in FALLBACK_CONTAINERS
    ]


def load_buca_containers() -> list[dict]:
    """18 konteyner döndürür: önce OSM, eksik kalırsa gerçekçi fallback noktalarıyla tamamlanır."""
    osm = fetch_osm_containers()
    if len(osm) >= TARGET_COUNT:
        items = osm[:TARGET_COUNT]
    else:
        items = list(osm)
        for fb in fallback_containers():
            if len(items) >= TARGET_COUNT:
                break
            if all(haversine_m((fb["lat"], fb["lon"]), (o["lat"], o["lon"])) > 60 for o in items):
                items.append(fb)
    # Kodlar kuzeybatıdan güneydoğuya kararlı sırada atanır
    items.sort(key=lambda p: (-round(p["lat"], 3), p["lon"]))
    for i, it in enumerate(items, start=1):
        it["code"] = f"BUCA-{i:03d}"
        # deterministik başlangıç doluluğu: birkaçı sarı (>=%75) başlar
        it["fill_level"] = [22, 48, 81, 35, 63, 18, 77, 41, 29, 86, 54, 33, 69, 25, 79, 44, 58, 37][(i - 1) % 18]
    return items


def bearing_deg(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lat2 = math.radians(a[0]), math.radians(b[0])
    dlon = math.radians(b[1] - a[1])
    x = math.sin(dlon) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360) % 360
