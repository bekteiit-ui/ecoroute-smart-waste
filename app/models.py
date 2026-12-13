"""SQLAlchemy modelleri — PostgreSQL, MS SQL Server ve SQLite ile uyumlu.

Uyumluluk notları:
- Türkçe karakter içeren tüm metinler Unicode/UnicodeText'tir → MS SQL'de NVARCHAR(n)/NVARCHAR(max)
  (String/Text kullanılsaydı MS SQL VARCHAR üretir ve "ş, ğ, ı" gibi karakterler bozulabilirdi).
  PostgreSQL ve SQLite'ta bunlar normal VARCHAR/TEXT olarak oluşur.
- Tüm metin alanları uzunluk belirtir; JSON yerine UnicodeText kullanılır, (de)serileştirme uygulamadadır.
- Tarih alanları timezone'suz UTC olarak saklanır.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Unicode, UnicodeText
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# Konteyner durumları
C_NORMAL = "NORMAL"            # Yeşil  (<%75)
C_WARNING = "WARNING"          # Sarı   (>=%75)
C_FULL_URGENT = "FULL_URGENT"  # Kırmızı yanıp sönen (vatandaş QR "DOLU" ihbarı)

# Kamyon durumları
T_AVAILABLE = "AVAILABLE"      # Boş / Müsait — boşaltma tesisinde bekler
T_EN_ROUTE = "EN_ROUTE"        # Görevde
T_OUT_OF_SERVICE = "OUT_OF_SERVICE"  # Bakımda / servis dışı (görev atanmaz)

# Dispatch durumları
D_ACTIVE = "ACTIVE"
D_COMPLETED = "COMPLETED"
D_REROUTED = "REROUTED"


class Depot(Base):
    __tablename__ = "depot"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Unicode(160), nullable=False)
    address: Mapped[str] = mapped_column(Unicode(255), default="")
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)


class Container(Base):
    __tablename__ = "containers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)  # BUCA-001
    neighborhood: Mapped[str] = mapped_column(Unicode(120), default="")
    street: Mapped[str] = mapped_column(Unicode(200), default="")
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    waste_type: Mapped[str] = mapped_column(String(40), default="waste_disposal")
    source: Mapped[str] = mapped_column(String(20), default="fallback")  # osm | fallback
    osm_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    fill_level: Mapped[int] = mapped_column(Integer, default=30)  # %
    status: Mapped[str] = mapped_column(String(20), default=C_NORMAL, index=True)
    reported_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    report_count: Mapped[int] = mapped_column(Integer, default=0)
    assigned_truck_id: Mapped[int | None] = mapped_column(ForeignKey("trucks.id"), nullable=True)
    last_emptied_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Truck(Base):
    __tablename__ = "trucks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)   # KMY-01
    plate: Mapped[str] = mapped_column(String(20), nullable=False)               # 35 BUC 101
    driver: Mapped[str] = mapped_column(Unicode(120), default="")
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=T_AVAILABLE, index=True)
    load_pct: Mapped[float] = mapped_column(Float, default=0.0)
    capacity_kg: Mapped[int] = mapped_column(Integer, default=8000)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class DispatchLog(Base):
    __tablename__ = "dispatch_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    truck_id: Mapped[int] = mapped_column(ForeignKey("trucks.id"), index=True, nullable=False)
    container_id: Mapped[int] = mapped_column(ForeignKey("containers.id"), index=True, nullable=False)  # 1. sıradaki
    trigger: Mapped[str] = mapped_column(String(30), default="QR_REPORT")  # QR_REPORT | SIMULATION | REROUTE
    status: Mapped[str] = mapped_column(String(20), default=D_ACTIVE, index=True)
    routing_source: Mapped[str] = mapped_column(String(20), default="osrm")  # osrm | fallback
    distance_m: Mapped[float] = mapped_column(Float, default=0.0)
    duration_s: Mapped[float] = mapped_column(Float, default=0.0)
    anim_duration_s: Mapped[float] = mapped_column(Float, default=30.0)
    geometry_json: Mapped[str] = mapped_column(UnicodeText, default="[]")  # [[lat, lon], ...]
    stops_json: Mapped[str] = mapped_column(UnicodeText, default="[]")     # [{type, code, lat, lon, frac, served}]
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    note: Mapped[str] = mapped_column(Unicode(255), default="")


class StaffUser(Base):
    __tablename__ = "staff_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(Unicode(120), nullable=False)
    department: Mapped[str] = mapped_column(Unicode(120), default="Temizlik İşleri Dairesi")
    role: Mapped[str] = mapped_column(String(30), default="operator")  # admin | operator (sürücü personel)
    truck_id: Mapped[int | None] = mapped_column(ForeignKey("trucks.id"), nullable=True)  # sürücünün kamyonu
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)  # geçici şifre verildiyse
    reset_requested_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # "şifremi unuttum"
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AppSetting(Base):
    """Yöneticinin kaydettiği resmi değerler (motorin fiyatı, filo, kur vb.)."""
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Unicode(120), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    updated_by: Mapped[str] = mapped_column(Unicode(160), default="")
