"""İzmir Büyükşehir / Buca Belediyesi personel kimlik doğrulaması (JWT)."""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import StaffUser, utcnow
from app.schemas import LoginIn, RegisterIn, StaffOut, TokenOut

log = logging.getLogger("ecoroute.auth")

SECRET_KEY = os.getenv("SECRET_KEY") or os.getenv("JWT_SECRET") or ""
if not SECRET_KEY:
    SECRET_KEY = "ecoroute-dev-secret-CHANGE-ME-in-production"
    log.warning("SECRET_KEY tanımlı değil → geliştirme anahtarı kullanılıyor. Üretimde .env'e SECRET_KEY ekleyin!")
ALGORITHM = "HS256"
ACCESS_TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", "720"))  # 12 saat (vardiya)

# Yalnızca belediye e-posta alan adlarıyla kayıt
STAFF_EMAIL_DOMAINS = [d.strip().lower() for d in os.getenv("STAFF_EMAIL_DOMAINS", "buca.bel.tr,izmir.bel.tr").split(",") if d.strip()]
STAFF_REGISTRATION_CODE = os.getenv("STAFF_REGISTRATION_CODE", "").strip()  # boşsa kod istenmez

DEFAULT_ADMIN_EMAIL = os.getenv("DEFAULT_ADMIN_EMAIL", "admin@buca.bel.tr").lower()
DEFAULT_ADMIN_PASSWORD = os.getenv("DEFAULT_ADMIN_PASSWORD", "Buca2026!")

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer = HTTPBearer(auto_error=False)

router = APIRouter(prefix="/api/auth", tags=["Personel Kimlik Doğrulama"])


def hash_password(p: str) -> str:
    return pwd_context.hash(p)


def verify_password(p: str, hashed: str) -> bool:
    try:
        return pwd_context.verify(p, hashed)
    except Exception:
        return False


def create_access_token(user: StaffUser) -> str:
    exp = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_MINUTES)
    return jwt.encode({"sub": str(user.id), "email": user.email, "role": user.role, "exp": exp},
                      SECRET_KEY, algorithm=ALGORITHM)


def get_current_staff(creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                      db: Session = Depends(get_db)) -> StaffUser:
    unauthorized = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                                 detail="Personel girişi gerekli",
                                 headers={"WWW-Authenticate": "Bearer"})
    if creds is None or creds.scheme.lower() != "bearer":
        raise unauthorized
    try:
        payload = jwt.decode(creds.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = int(payload.get("sub"))
    except (JWTError, TypeError, ValueError):
        raise unauthorized
    user = db.get(StaffUser, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


def require_admin(user: StaffUser = Depends(get_current_staff)) -> StaffUser:
    """Yalnızca yönetici rolündeki personelin yapabileceği işlemler için."""
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Bu işlemi yalnızca yönetici yapabilir")
    return user


def ensure_default_admin(db: Session) -> None:
    if db.scalar(select(StaffUser).where(StaffUser.email == DEFAULT_ADMIN_EMAIL)):
        return
    db.add(StaffUser(email=DEFAULT_ADMIN_EMAIL, full_name="Buca Belediyesi Operasyon Yöneticisi",
                     department="Temizlik İşleri Dairesi Başkanlığı", role="admin",
                     hashed_password=hash_password(DEFAULT_ADMIN_PASSWORD)))
    db.commit()
    log.info("Varsayılan personel hesabı oluşturuldu: %s", DEFAULT_ADMIN_EMAIL)


@router.post("/register", response_model=StaffOut, status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    domain = body.email.rsplit("@", 1)[-1]
    if STAFF_EMAIL_DOMAINS and domain not in STAFF_EMAIL_DOMAINS:
        raise HTTPException(403, f"Yalnızca belediye e-postalarıyla kayıt olunabilir ({', '.join('@' + d for d in STAFF_EMAIL_DOMAINS)})")
    if STAFF_REGISTRATION_CODE and body.registration_code != STAFF_REGISTRATION_CODE:
        raise HTTPException(403, "Personel kayıt kodu hatalı")
    if db.scalar(select(StaffUser).where(StaffUser.email == body.email)):
        raise HTTPException(409, "Bu e-posta ile kayıtlı bir personel zaten var")
    user = StaffUser(email=body.email, full_name=body.full_name.strip(), department=body.department.strip(),
                     role="operator", hashed_password=hash_password(body.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(StaffUser).where(StaffUser.email == body.email))
    if user is None or not user.is_active or not verify_password(body.password, user.hashed_password):
        raise HTTPException(401, "E-posta veya şifre hatalı")
    user.last_login_at = utcnow()
    db.commit()
    db.refresh(user)
    return TokenOut(access_token=create_access_token(user), expires_in=ACCESS_TOKEN_MINUTES * 60,
                    user=StaffOut.model_validate(user))


@router.get("/me", response_model=StaffOut)
def me(user: StaffUser = Depends(get_current_staff)):
    return user
