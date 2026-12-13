"""Veritabanı bağlantısı.

DATABASE_URL örnekleri:
  PostgreSQL (Supabase / Neon):
    postgresql://kullanici:sifre@host:5432/postgres?sslmode=require
  MS SQL Server:
    mssql+pyodbc://kullanici:sifre@host:1433/ecoroute?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes

DATABASE_URL tanımlı değilse uygulama çökmez; yerel SQLite dosyasına (./ecoroute.db) düşer.
"""
from __future__ import annotations

import logging
import os

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

try:  # .env dosyası varsa yükle (python-dotenv opsiyonel)
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover
    pass

log = logging.getLogger("ecoroute.db")

SQLITE_FALLBACK_URL = "sqlite:///./ecoroute.db"


def _normalize_url(raw: str | None) -> str:
    url = (raw or "").strip().strip('"').strip("'")
    if not url:
        log.warning("DATABASE_URL tanımlı değil → yerel SQLite fallback kullanılıyor (%s)", SQLITE_FALLBACK_URL)
        return SQLITE_FALLBACK_URL
    # Heroku/Render/Supabase bazen 'postgres://' verir; SQLAlchemy 2 'postgresql://' ister.
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return _quote_password(url)


def _quote_password(url: str) -> str:
    """Şifrede @ # / ? gibi karakterler varsa URL'yi bozmasın diye şifreyi kodlar."""
    from urllib.parse import quote, unquote
    if "://" not in url or url.startswith("sqlite"):
        return url
    scheme, rest = url.split("://", 1)
    if "@" not in rest:
        return url
    creds, host = rest.rsplit("@", 1)
    if ":" not in creds:
        return url
    user, pwd = creds.split(":", 1)
    return f"{scheme}://{user}:{quote(unquote(pwd), safe='')}@{host}"


def _safe(exc: Exception) -> str:
    """Hata mesajını şifre sızdırmayacak şekilde kısaltır."""
    return type(exc).__name__


DATABASE_URL = _normalize_url(os.getenv("DATABASE_URL"))
IS_SQLITE = DATABASE_URL.startswith("sqlite")
IS_MSSQL = DATABASE_URL.startswith("mssql")


def _make_engine(url: str):
    kwargs: dict = {"pool_pre_ping": True, "future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    elif url.startswith("mssql"):
        kwargs["fast_executemany"] = True
        kwargs["pool_recycle"] = 1800
    else:  # PostgreSQL (Supabase pooler / Neon serverless bağlantıları için)
        kwargs["pool_recycle"] = 300
        kwargs["pool_size"] = 5
        kwargs["max_overflow"] = 5
    return create_engine(url, **kwargs)


try:
    engine = _make_engine(DATABASE_URL)
except Exception as exc:  # Sürücü eksikse (ör. pyodbc) yerelde çökme yerine SQLite'a düş
    log.error("Veritabanı motoru oluşturulamadı (%s). DATABASE_URL'yi kontrol edin. SQLite fallback devrede.", _safe(exc))
    DATABASE_URL = SQLITE_FALLBACK_URL
    IS_SQLITE, IS_MSSQL = True, False
    engine = _make_engine(DATABASE_URL)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Tabloları oluşturur. Uzak veritabanına ulaşılamazsa SQLite'a geçer."""
    global engine, DATABASE_URL, IS_SQLITE, IS_MSSQL
    from app import models  # noqa: F401  (modellerin Base'e kaydı için)

    try:
        Base.metadata.create_all(bind=engine)
    except Exception as exc:
        if IS_SQLITE:
            raise
        log.error("Uzak veritabanına bağlanılamadı (%s). Yerel SQLite fallback'e geçiliyor.", _safe(exc))
        DATABASE_URL = SQLITE_FALLBACK_URL
        IS_SQLITE, IS_MSSQL = True, False
        engine = _make_engine(DATABASE_URL)
        SessionLocal.configure(bind=engine)
        Base.metadata.create_all(bind=engine)
    _ensure_columns()


# Sonradan eklenen kolonlar: (tablo, kolon, PostgreSQL/SQLite tanımı, MS SQL tanımı)
_LATE_COLUMNS = [
    ("staff_users", "truck_id", "INTEGER", "INT NULL"),
    ("staff_users", "must_change_password", "BOOLEAN NOT NULL DEFAULT {false}", "BIT NOT NULL DEFAULT 0"),
    ("staff_users", "reset_requested_at", "TIMESTAMP NULL", "DATETIME2 NULL"),
]


def _ensure_columns() -> None:
    """Eski veritabanlarına sonradan eklenen kolonları ekler (veri silmeden, güvenli geçiş)."""
    insp = inspect(engine)
    for table, col, generic, mssql in _LATE_COLUMNS:
        try:
            cols = {c["name"] for c in insp.get_columns(table)}
        except Exception:
            continue
        if col in cols:
            continue
        if IS_MSSQL:
            sql = f"ALTER TABLE {table} ADD {col} {mssql}"
        else:
            sql = f"ALTER TABLE {table} ADD COLUMN {col} " + generic.format(false="0" if IS_SQLITE else "FALSE")
        with engine.begin() as conn:
            conn.execute(text(sql))
        log.info("%s.%s kolonu eklendi", table, col)


def db_backend_name() -> str:
    if IS_SQLITE:
        return "sqlite (yerel fallback)"
    if IS_MSSQL:
        return "mssql"
    return "postgresql"
