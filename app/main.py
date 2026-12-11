"""EcoRoute — Akıllı Atık Toplama ve Dinamik Rota Optimizasyonu (İzmir / Buca pilotu).

Yerel:   uvicorn app.main:app --reload
Render:  uvicorn app.main:app --host 0.0.0.0 --port $PORT
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import database
from app.routers import auth, operations

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
log = logging.getLogger("ecoroute")

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.init_db()
    db = database.SessionLocal()
    try:
        auth.ensure_default_admin(db)
        operations.seed_operations(db)
    except Exception as exc:  # seed hatası uygulamayı düşürmesin
        log.exception("Başlangıç verisi yüklenemedi: %s", exc)
    finally:
        db.close()
    log.info("EcoRoute hazır — veritabanı: %s", database.db_backend_name())
    yield


app = FastAPI(
    title="EcoRoute — Buca Akıllı Atık Toplama",
    description="QR ihbarlı canlı dispatch, OSRM + 2-Opt rota optimizasyonu, JWT korumalı belediye paneli.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

app.include_router(auth.router)
app.include_router(operations.public_router)
app.include_router(operations.router)

app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/qr/{container_code}", include_in_schema=False)
def citizen_qr_page(container_code: str):
    # Kayıtsız vatandaş ekranı: sayfa konteyner kodunu adresten okur
    return FileResponse(FRONTEND_DIR / "qr.html", headers={"Cache-Control": "no-cache"})


@app.get("/health", tags=["Sistem"])
def health():
    return JSONResponse({"status": "ok", "database": database.db_backend_name()})
