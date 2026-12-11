from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routers import operations


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def token(client):
    r = client.post("/api/auth/login", json={"email": "admin@buca.bel.tr", "password": "Buca2026!"})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def auth(t):
    return {"Authorization": f"Bearer {t}"}


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_protected_endpoints_require_jwt(client):
    assert client.get("/api/state").status_code == 401
    assert client.get("/api/containers").status_code == 401


def test_register_only_municipal_domains(client):
    bad = client.post("/api/auth/register", json={"email": "x@gmail.com", "password": "Sifre1234", "full_name": "Test Kişi"})
    assert bad.status_code == 403
    ok = client.post("/api/auth/register", json={"email": "hasan@buca.bel.tr", "password": "Sifre1234", "full_name": "Hasan Test"})
    assert ok.status_code == 201
    login = client.post("/api/auth/login", json={"email": "hasan@buca.bel.tr", "password": "Sifre1234"})
    assert login.status_code == 200


def test_each_container_has_its_own_qr(client):
    a = client.get("/api/containers/BUCA-001/qr-image")
    b = client.get("/api/containers/BUCA-002/qr-image")
    assert a.status_code == b.status_code == 200
    assert a.headers["content-type"] == "image/png"
    assert a.headers["x-qr-target"] == "https://ecoroute.test/qr/BUCA-001"
    assert b.headers["x-qr-target"] == "https://ecoroute.test/qr/BUCA-002"
    assert a.content != b.content
    assert client.get("/api/containers/BUCA-999/qr-image").status_code == 404


def test_citizen_page_is_public(client):
    r = client.get("/qr/BUCA-007")
    assert r.status_code == 200 and "DOLU" in r.text
    info = client.get("/api/qr/BUCA-007").json()
    assert info["code"] == "BUCA-007"


def test_report_full_dispatches_nearest_truck_and_completes(client, token, monkeypatch):
    client.post("/api/simulate/reset", headers=auth(token))
    r = client.post("/api/qr/BUCA-007/report-full")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["queue_position"] == 1
    assert body["container"]["status"] == "FULL_URGENT"
    assert body["truck_plate"]

    state = client.get("/api/state", headers=auth(token)).json()
    active = [d for d in state["dispatches"] if d["status"] == "ACTIVE"]
    assert len(active) == 1
    assert active[0]["stops"][0]["code"] == "BUCA-007"
    assert active[0]["stops"][-1]["type"] == "depot"
    assert state["queue"][0]["code"] == "BUCA-007"

    # Aynı konteyneri tekrar bildirmek ikinci kamyon göndermez
    again = client.post("/api/qr/BUCA-007/report-full").json()
    assert again["already_reported"] is True

    # Zamanı ileri sar → kamyon konteyneri boşaltır, tesise döner, müsait olur
    real = operations.utcnow
    monkeypatch.setattr(operations, "utcnow", lambda: real() + timedelta(seconds=600))
    state = client.get("/api/state", headers=auth(token)).json()
    c7 = next(c for c in state["containers"] if c["code"] == "BUCA-007")
    assert c7["status"] == "NORMAL" and c7["fill_level"] == 5
    assert all(t["status"] == "AVAILABLE" for t in state["trucks"])
    assert not [d for d in state["dispatches"] if d["status"] == "ACTIVE"]


def test_all_trucks_busy_reroutes(client, token):
    client.post("/api/simulate/reset", headers=auth(token))
    trucks = client.get("/api/trucks", headers=auth(token)).json()
    assert len(trucks) == 25  # Buca filosu: 25 çöp toplama aracı
    for t in trucks[1:]:  # bir araç dışında hepsini bakıma al
        assert client.patch(f"/api/trucks/{t['id']}", headers=auth(token), json={"in_service": False}).status_code == 200
    for code in ["BUCA-001", "BUCA-012"]:
        assert client.post(f"/api/qr/{code}/report-full").status_code == 200
    state = client.get("/api/state", headers=auth(token)).json()
    assert state["kpis"]["trucks_available"] == 0 and state["kpis"]["trucks_out"] == 24
    assert any(d["status"] == "REROUTED" for d in state["dispatches"])
    assert state["queue"][0]["code"] == "BUCA-012"
    # görevdeki araç bakıma alınamaz
    assert client.patch(f"/api/trucks/{trucks[0]['id']}", headers=auth(token), json={"in_service": False}).status_code == 409
    for t in trucks[1:]:
        client.patch(f"/api/trucks/{t['id']}", headers=auth(token), json={"in_service": True})


def test_admin_adds_truck_and_container(client, token):
    op = client.post("/api/auth/register", json={"email": "bek@buca.bel.tr", "password": "Sifre1234", "full_name": "Bek Sürücü"})
    assert op.status_code == 201
    drv = client.post("/api/auth/login", json={"email": "bek@buca.bel.tr", "password": "Sifre1234"}).json()["access_token"]
    assert client.post("/api/trucks", headers=auth(drv), json={"plate": "35 ECO 001"}).status_code == 403

    r = client.post("/api/trucks", headers=auth(token), json={"plate": "35 eco 001", "capacity_kg": 12000})
    assert r.status_code == 201 and r.json()["plate"] == "35 ECO 001" and r.json()["status"] == "AVAILABLE"
    assert client.post("/api/trucks", headers=auth(token), json={"plate": "35 ECO 001"}).status_code == 409

    c = client.post("/api/containers", headers=auth(token),
                    json={"neighborhood": "Kozağaç", "street": "63 Sokak", "lat": 38.372, "lon": 27.19})
    assert c.status_code == 201 and c.json()["code"] == "BUCA-019"
    assert client.get("/api/containers/BUCA-019/qr-image").status_code == 200
    assert client.post("/api/containers", headers=auth(token),
                       json={"neighborhood": "X", "street": "Ankara", "lat": 39.9, "lon": 32.8}).status_code == 422
    assert client.delete("/api/containers/BUCA-019", headers=auth(drv)).status_code == 403
    assert client.delete("/api/containers/BUCA-019", headers=auth(token)).status_code == 200
    # görev geçmişi olan konteyner silinemez
    assert client.delete("/api/containers/BUCA-007", headers=auth(token)).status_code == 409


def test_savings_includes_costs(client, token):
    s = client.get("/api/analytics/savings", headers=auth(token)).json()
    assert s["savings"]["yearly"]["tl_saved"] > 0
    assert s["costs"]["infra_usd_month"] == 57.0
    assert s["costs"]["dev_tl_one_time"] == 210000.0


def _login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def test_only_admin_can_change_settings(client, token):
    op = _login(client, "hasan@buca.bel.tr", "Sifre1234")
    assert client.get("/api/settings", headers=auth(op)).status_code == 200
    denied = client.put("/api/settings", headers=auth(op), json={"values": {"fuel_price": 1.0}})
    assert denied.status_code == 403
    assert client.post("/api/simulate/reset", headers=auth(op)).status_code == 403

    ok = client.put("/api/settings", headers=auth(token), json={"values": {"fuel_price": 95.5}})
    assert ok.status_code == 200
    assert ok.json()["values"]["fuel_price"] == 95.5
    assert client.get("/api/analytics/savings", headers=auth(op)).status_code == 403
    assert client.post("/api/simulate/random-report", headers=auth(op)).status_code == 403
    assert client.get("/api/staff", headers=auth(op)).status_code == 403
    s = client.get("/api/analytics/savings", headers=auth(token)).json()
    assert s["inputs"]["fuel_price"] == 95.5
    bad = client.put("/api/settings", headers=auth(token), json={"values": {"bilinmeyen": 1}})
    assert bad.status_code == 422
    client.put("/api/settings", headers=auth(token), json={"values": {"fuel_price": 87.20}})


def test_driver_sees_only_own_task(client, token):
    reg = client.post("/api/auth/register", json={"email": "arman@buca.bel.tr", "password": "Sifre1234", "full_name": "Arman Sürücü"})
    assert reg.status_code == 201
    driver_id = reg.json()["id"]
    drv = _login(client, "arman@buca.bel.tr", "Sifre1234")
    assert client.get("/api/driver/me", headers=auth(drv)).json()["truck"] is None

    client.post("/api/simulate/reset", headers=auth(token))
    trucks = client.get("/api/trucks", headers=auth(token)).json()
    r = client.patch(f"/api/staff/{driver_id}", headers=auth(token), json={"truck_id": trucks[0]["id"]})
    assert r.status_code == 200 and r.json()["truck_id"] == trucks[0]["id"]

    assert client.post("/api/qr/BUCA-007/report-full").status_code == 200
    me = client.get("/api/driver/me", headers=auth(drv)).json()
    assert me["truck"]["id"] == trucks[0]["id"]
    assert me["active"] is not None and me["active"]["container_code"] == "BUCA-007"
    assert me["notifications"][0]["container_code"] == "BUCA-007"

    r = client.patch(f"/api/staff/{driver_id}", headers=auth(token), json={"truck_id": 0})
    assert r.json()["truck_id"] is None


def test_admin_manages_staff_roles(client, token):
    staff = client.get("/api/staff", headers=auth(token)).json()
    hasan = next(u for u in staff if u["email"] == "hasan@buca.bel.tr")
    admin = next(u for u in staff if u["email"] == "admin@buca.bel.tr")
    op = _login(client, "hasan@buca.bel.tr", "Sifre1234")
    assert client.patch(f"/api/staff/{admin['id']}", headers=auth(op), json={"role": "operator"}).status_code == 403
    assert client.patch(f"/api/staff/{admin['id']}", headers=auth(token), json={"role": "operator"}).status_code == 400
    r = client.patch(f"/api/staff/{hasan['id']}", headers=auth(token), json={"role": "admin"})
    assert r.status_code == 200 and r.json()["role"] == "admin"
    r = client.patch(f"/api/staff/{hasan['id']}", headers=auth(token), json={"is_active": False})
    assert r.json()["is_active"] is False
    assert client.post("/api/auth/login", json={"email": "hasan@buca.bel.tr", "password": "Sifre1234"}).status_code == 401
