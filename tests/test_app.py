from fastapi.testclient import TestClient

from homedash.app import create_app
from homedash.config import LinkConfig

from .conftest import CFG
from .test_teslamate import FakeTeslaMate


def test_api_needs_login(client):
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/states").status_code == 401
    assert (
        client.post(
            "/api/call",
            json={"domain": "light", "service": "turn_on", "entity_id": "light.wohnzimmer"},
        ).status_code
        == 401
    )
    assert client.get("/api/camera/camera.eingang").status_code == 401


def test_wrong_password(client):
    r = client.post("/api/login", json={"username": "admin", "password": "falsch"})
    assert r.status_code == 401
    r = client.post("/api/login", json={"username": "niemand", "password": "geheim-genug"})
    assert r.status_code == 401


def test_login_rate_limit(client):
    for _ in range(3):
        client.post("/api/login", json={"username": "admin", "password": "falsch"})
    r = client.post("/api/login", json={"username": "admin", "password": "geheim-genug"})
    assert r.status_code == 429


def test_me_and_states(logged_in):
    assert logged_in.get("/api/me").json()["user"] == "admin"
    snap = logged_in.get("/api/states").json()
    assert snap["type"] == "snapshot"
    assert snap["states"][0]["entity_id"] == "light.wohnzimmer"


def test_call_forwards_to_ha(logged_in, fake_ha):
    r = logged_in.post(
        "/api/call",
        json={
            "domain": "light",
            "service": "turn_on",
            "entity_id": "light.wohnzimmer",
            "data": {"brightness_pct": 50},
        },
    )
    assert r.status_code == 200
    assert fake_ha.calls[-1] == {
        "type": "call_service",
        "domain": "light",
        "service": "turn_on",
        "service_data": {"brightness_pct": 50},
        "target": {"entity_id": ["light.wohnzimmer"]},
    }


def test_call_rejected_by_policy(logged_in, fake_ha):
    r = logged_in.post(
        "/api/call", json={"domain": "light", "service": "turn_on", "entity_id": "light.kueche"}
    )
    assert r.status_code == 403
    assert "nicht freigegeben" in r.json()["detail"]
    assert fake_ha.calls == []


def test_queries_check_entities(logged_in):
    assert logged_in.get("/api/camera/camera.garage").status_code == 403
    assert logged_in.get("/api/history", params={"entity_id": "sensor.geheim"}).status_code == 403
    assert logged_in.get("/api/forecast/light.wohnzimmer").status_code == 400


def test_websocket_requires_login(client):
    import pytest
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/api/ws") as ws:
        ws.receive_json()


def test_websocket_sends_snapshot(logged_in):
    with logged_in.websocket_connect("/api/ws") as ws:
        msg = ws.receive_json()
    assert msg["type"] == "snapshot"
    assert msg["connected"] is True


def test_security_headers(client):
    r = client.get("/api/health")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store"


def test_car_needs_auto_page(env, fake_ha):
    tm = FakeTeslaMate()
    with TestClient(create_app(env, CFG, fake_ha, tm)) as c:
        assert c.get("/api/car").status_code == 401
        c.post("/api/login", json={"username": "kind", "password": "auch-geheim"})
        assert c.get("/api/car").status_code == 403
        assert c.get("/api/car/visited").status_code == 403
        c.post("/api/login", json={"username": "admin", "password": "geheim-genug"})
        assert c.get("/api/car").json() == {"car": {"name": "Auto"}}
        assert c.get("/api/car/visited?days=30").status_code == 200
        assert c.get("/api/car/visited").status_code == 200
        assert tm.asked == [30, None]
        assert c.get("/api/car/visited?days=-1").status_code == 422


def test_car_without_teslamate(logged_in):
    r = logged_in.get("/api/car")
    assert r.status_code == 424
    assert "nicht eingerichtet" in r.json()["detail"]


def test_server_links_need_server_page(env, fake_ha):
    links = [
        {"name": "Proxmox", "url": "https://pve.example", "ip": "https://192.0.2.2:8006"},
        {"name": "OPNsense", "ip": "https://192.0.2.1"},
    ]
    cfg = CFG.model_copy(update={"links": [LinkConfig(**x) for x in links]})
    with TestClient(create_app(env, cfg, fake_ha)) as c:
        assert c.get("/api/server/links").status_code == 401
        c.post("/api/login", json={"username": "kind", "password": "auch-geheim"})
        assert c.get("/api/server/links").status_code == 403
        c.post("/api/login", json={"username": "admin", "password": "geheim-genug"})
        assert c.get("/api/server/links").json() == links


def test_server_and_network_need_their_page(env, fake_ha):
    with TestClient(create_app(env, CFG, fake_ha)) as c:
        assert c.get("/api/server").status_code == 401
        c.post("/api/login", json={"username": "kind", "password": "auch-geheim"})
        assert c.get("/api/server").status_code == 403
        assert c.get("/api/network").status_code == 403
        assert c.get("/api/speedtest").status_code == 403
        assert c.post("/api/speedtest/run").status_code == 403
        c.post("/api/login", json={"username": "admin", "password": "geheim-genug"})
        srv = c.get("/api/server").json()
        assert srv["proxmox"]["missing"] == ["PROXMOX_URL", "PROXMOX_TOKEN"]
        assert srv["docker"] == {"missing": ["DOCKER_HOSTS"]}
        net = c.get("/api/network").json()
        assert "missing" in net["opnsense"] and "missing" in net["pihole"]
        assert net["devices"] == []
        assert c.get("/api/speedtest").json() == {"missing": ["SPEEDTEST_URL"]}
        assert c.post("/api/speedtest/run").status_code == 409
