import time

import pytest
from fastapi.testclient import TestClient

import homedash.app
from homedash.app import create_app
from homedash.auth import GUEST_PAGES, GuestStore
from tests.conftest import CFG


def guest_login(client, token):
    return client.post("/api/guest/login", json={"token": token})


@pytest.fixture
def token(env):
    return GuestStore(env.data_dir / "guest.json").load().token


@pytest.fixture
def as_guest(client, token):
    r = guest_login(client, token)
    assert r.status_code == 200
    return client


def test_guest_code_logs_in_with_restricted_rights(as_guest, fake_ha):
    me = as_guest.get("/api/me").json()
    assert me["user"] == "Gast" and me["role"] == "guest"
    assert (me["admin"], me["control"], me["camera"]) == (False, False, False)
    assert me["pages"] == list(GUEST_PAGES)
    assert me["guest_until"] == pytest.approx(time.time() + 24 * 3600, abs=60)
    assert as_guest.get("/api/states").status_code == 200

    r = as_guest.post(
        "/api/call",
        json={"domain": "light", "service": "turn_on", "entity_id": "light.wohnzimmer"},
    )
    assert r.status_code == 403
    assert fake_ha.calls == []
    assert as_guest.get("/api/camera/camera.eingang").status_code == 403
    assert as_guest.get("/api/car").status_code == 403
    assert as_guest.get("/api/users").status_code == 403
    assert as_guest.get("/api/guest").status_code == 403
    assert as_guest.post("/api/guest/rotate").status_code == 403
    r = as_guest.post("/api/me/password", json={"current": "x", "password": "neues-passwort"})
    assert r.status_code == 403


def test_wrong_code_is_rejected(client):
    r = guest_login(client, "falsch")
    assert r.status_code == 403
    assert "gilt nicht" in r.json()["detail"]
    assert client.get("/api/me").status_code == 401
    assert guest_login(client, "ä" * 10).status_code == 403


def test_guest_login_is_rate_limited(client, token):
    for _ in range(3):
        guest_login(client, "falsch")
    assert guest_login(client, token).status_code == 429


def test_guest_session_expires(as_guest, monkeypatch):
    later = time.time() + 24 * 3600 + 1
    monkeypatch.setattr(homedash.auth.time, "time", lambda: later)
    assert as_guest.get("/api/me").status_code == 401


def test_rescan_starts_new_period(as_guest, token, monkeypatch):
    first = as_guest.get("/api/me").json()["guest_until"]
    now = time.time() + 3600
    monkeypatch.setattr(homedash.app.time, "time", lambda: now)
    guest_login(as_guest, token)
    assert as_guest.get("/api/me").json()["guest_until"] > first


def test_scan_keeps_own_account(logged_in, token):
    r = guest_login(logged_in, token)
    assert r.json() == {"user": "admin", "role": "admin"}
    assert logged_in.get("/api/me").json()["role"] == "admin"


def test_rotate_ends_guest_sessions(env, fake_ha, logged_in, token):
    with TestClient(create_app(env, CFG, fake_ha)) as guest:
        assert guest_login(guest, token).status_code == 200
        new = logged_in.post("/api/guest/rotate").json()["token"]
        assert new != token
        assert guest.get("/api/me").status_code == 401
        assert guest_login(guest, token).status_code == 403
        assert guest_login(guest, new).status_code == 200


def test_admin_sets_guest_rights_and_switches_off(env, fake_ha, logged_in, token):
    g = logged_in.get("/api/guest").json()
    assert g["enabled"] and g["token"] == token and g["hours"] == 24
    assert "admin" not in g

    r = logged_in.put("/api/guest", json={"control": True, "pages": ["weather", "overview"]})
    assert r.status_code == 200
    assert r.json()["pages"] == ["overview", "weather"]
    assert logged_in.put("/api/guest", json={"admin": True}).status_code == 422

    with TestClient(create_app(env, CFG, fake_ha)) as guest:
        guest_login(guest, token)
        assert guest.get("/api/me").json()["control"] is True

        logged_in.put("/api/guest", json={"enabled": False})
        assert guest.get("/api/me").status_code == 401
        assert guest_login(guest, token).status_code == 403

        # Wieder an: der gedruckte Code gilt, alte Anmeldungen nicht
        logged_in.put("/api/guest", json={"enabled": True})
        assert guest.get("/api/me").status_code == 401
        assert guest_login(guest, token).status_code == 200


def test_guest_file_cannot_grant_admin(env, as_guest):
    store = GuestStore(env.data_dir / "guest.json")
    guest = store.load()
    store.save(guest.model_copy(update={"perms": guest.perms.model_copy(update={"admin": True})}))
    me = as_guest.get("/api/me").json()
    assert me["admin"] is False
    assert as_guest.get("/api/users").status_code == 403


def test_open_stream_ends_when_login_no_longer_valid(as_guest, monkeypatch):
    from starlette.websockets import WebSocketDisconnect

    # Erste Prüfung beim Verbinden gilt noch, die nächste (vor dem Snapshot) nicht mehr
    answers = iter([True])
    monkeypatch.setattr(homedash.app, "WS_RECHECK_S", -1)
    monkeypatch.setattr(homedash.app, "websocket_user", lambda _: next(answers, None))
    with pytest.raises(WebSocketDisconnect) as e, as_guest.websocket_connect("/api/ws") as ws:
        ws.receive_json()
    assert e.value.code == 4401


def test_guest_has_no_stored_layout(as_guest):
    assert as_guest.get("/api/me").json()["layout"] == {}
    assert as_guest.put("/api/me/layout/weather", json={"order": ["Jetzt"]}).status_code == 403
