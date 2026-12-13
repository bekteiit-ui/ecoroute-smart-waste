from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Auth ----------
class RegisterIn(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=72)
    full_name: str = Field(min_length=3, max_length=120)
    department: str = Field(default="Temizlik İşleri Dairesi", max_length=120)
    registration_code: str | None = None

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not EMAIL_RE.match(v):
            raise ValueError("Geçerli bir e-posta adresi girin")
        return v


class LoginIn(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return v.strip().lower()


class StaffOut(ORM):
    id: int
    email: str
    full_name: str
    department: str
    role: str
    is_active: bool
    truck_id: int | None = None
    must_change_password: bool = False
    reset_requested_at: datetime | None = None
    created_at: datetime
    last_login_at: datetime | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: StaffOut
    password_is_default: bool = False


# ---------- Domain ----------
class DepotOut(ORM):
    id: int
    name: str
    address: str
    lat: float
    lon: float


class ContainerOut(ORM):
    id: int
    code: str
    neighborhood: str
    street: str
    lat: float
    lon: float
    waste_type: str
    source: str
    osm_id: str | None = None
    fill_level: int
    status: str
    reported_at: datetime | None = None
    report_count: int
    assigned_truck_id: int | None = None
    last_emptied_at: datetime | None = None


class TruckOut(ORM):
    id: int
    code: str
    plate: str
    driver: str
    lat: float
    lon: float
    status: str
    load_pct: float
    capacity_kg: int


class StopOut(BaseModel):
    type: str  # container | depot
    code: str
    name: str = ""
    lat: float
    lon: float
    frac: float
    served: bool = False


class DispatchOut(BaseModel):
    id: int
    truck_id: int
    truck_plate: str
    container_code: str
    trigger: str
    status: str
    routing_source: str
    distance_m: float
    duration_s: float
    anim_duration_s: float
    started_at: datetime
    completed_at: datetime | None = None
    elapsed_s: float = 0.0
    progress: float = 0.0
    geometry: list[list[float]] = []
    stops: list[StopOut] = []
    note: str = ""


class PublicContainerOut(BaseModel):
    code: str
    neighborhood: str
    street: str
    lat: float
    lon: float
    status: str
    fill_level: int


class ReportResult(BaseModel):
    ok: bool
    message: str
    container: PublicContainerOut
    queue_position: int
    truck_plate: str | None = None
    distance_km: float | None = None
    eta_min: float | None = None
    already_reported: bool = False


class StateOut(BaseModel):
    server_time: datetime
    depot: DepotOut | None
    containers: list[ContainerOut]
    trucks: list[TruckOut]
    dispatches: list[DispatchOut]
    queue: list[dict[str, Any]]
    kpis: dict[str, Any]


class StaffUpdate(BaseModel):
    role: str | None = None        # "admin" | "operator"
    is_active: bool | None = None
    truck_id: int | None = None    # 0 → kamyon atamasını kaldır


class SettingsIn(BaseModel):
    values: dict[str, float]


class TruckCreate(BaseModel):
    plate: str = Field(min_length=5, max_length=20)
    capacity_kg: int = Field(default=8000, ge=1000, le=40000)


class TruckUpdate(BaseModel):
    plate: str | None = Field(default=None, min_length=5, max_length=20)
    capacity_kg: int | None = Field(default=None, ge=1000, le=40000)
    in_service: bool | None = None


class ContainerCreate(BaseModel):
    neighborhood: str = Field(min_length=2, max_length=120)
    street: str = Field(min_length=2, max_length=200)
    lat: float
    lon: float


class ForgotIn(BaseModel):
    email: str


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=72)


class TempPasswordOut(BaseModel):
    staff_id: int
    email: str
    temporary_password: str
    message: str


class LocationIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    accuracy_m: float | None = None


class StopDoneIn(BaseModel):
    code: str  # konteyner kodu veya "DEPO"


class SensorIn(BaseModel):
    fill_level: int = Field(ge=0, le=100)
