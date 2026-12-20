import json

import pytest
from fastapi.testclient import TestClient

import homedash.auth
from homedash.app import create_app
from homedash.auth import PAGES, UserStore
from homedash.config import ROOT
from tests.conftest import CFG


@pytest.fixture(autouse=True)
def fast_bcrypt(monkeypatch):
    monkeypatch.setattr(homedash.auth, "hash_password", lambda pw: _fast(pw))
    monkeypatch.setattr("homedash.app.hash_password", lambda pw: _fast(pw))


def _fast(pw: str) -> str:
    from tests.conftest import fast_hash

    return fast_hash(pw)


def login(client, name, pw):
    return client.post("/api/login", json={"username": name, "password": pw})


def test_me_shows_permissions(logged_in):
    me = logged_in.get("/api/me").json()
    assert me["admin"] and me["control"] and me["camera"]
    assert me["pages"] == list(PAGES)


def test_restricted_user(as_kind, fake_ha):
    me = as_kind.get("/api/me").json()
    assert (me["admin"], me["control"], me["camera"]) == (False, False, False)
    assert me["pages"] == ["overview", "pets"]
    assert as_kind.get("/api/states").status_code == 200

    r = as_kind.post(
        "/api/call",
        json={"domain": "light", "service": "turn_on", "entity_id": "light.wohnzimmer"},
    )
    assert r.status_code == 403
    assert fake_ha.calls == []
    assert as_kind.get("/api/camera/camera.eingang").status_code == 403
    assert as_kind.get("/api/users").status_code == 403
    assert as_kind.delete("/api/users/admin").status_code == 403


def test_admin_creates_edits_and_deletes_user(logged_in, env):
    body = {"name": "gast", "password": "lang-genug-1", "control": True, "pages": ["weather"]}
    r = logged_in.post("/api/users", json=body)
    assert r.status_code == 201
    assert r.json() == {
        "name": "gast",
        "admin": False,
        "control": True,
        "camera": False,
        "pages": ["weather"],
    }
    assert logged_in.post("/api/users", json=body).status_code == 409
    # Hash und Version gehen nie an den Browser
    assert "hash" not in json.dumps(logged_in.get("/api/users").json())

    r = logged_in.put("/api/users/gast", json={"camera": True, "pages": ["pets", "overview"]})
    assert r.json()["pages"] == ["overview", "pets"]  # in Seiten-Reihenfolge
    assert r.json()["control"] is False

    assert logged_in.delete("/api/users/gast").status_code == 200
    assert "gast" not in UserStore(env.data_dir / "users.json").load()
    assert logged_in.delete("/api/users/gast").status_code == 404


def test_rejects_bad_input(logged_in):
    assert (
        logged_in.post("/api/users", json={"name": "x y", "password": "lang-genug-1"}).status_code
        == 422
    )
    assert logged_in.post("/api/users", json={"name": "neu", "password": "kurz"}).status_code == 422
    r = logged_in.put("/api/users/kind", json={"pages": ["admin"]})
    assert r.status_code == 422


def test_admin_cannot_lock_themself_out(logged_in):
    assert logged_in.delete("/api/users/admin").status_code == 400
    assert logged_in.put("/api/users/admin", json={"admin": False}).status_code == 400
    assert logged_in.get("/api/me").json()["admin"] is True


def test_deleted_user_loses_session(client, env):
    login(client, "kind", "auch-geheim")
    store = UserStore(env.data_dir / "users.json")
    users = store.load()
    del users["kind"]
    store.save(users)
    assert client.get("/api/states").status_code == 401


def test_password_reset_ends_other_sessions(env, fake_ha, logged_in):
    with TestClient(create_app(env, CFG, fake_ha)) as other:
        assert login(other, "kind", "auch-geheim").status_code == 200
        r = logged_in.put("/api/users/kind/password", json={"password": "neues-passwort"})
        assert r.status_code == 200
        assert other.get("/api/me").status_code == 401
        assert login(other, "kind", "auch-geheim").status_code == 401
        assert login(other, "kind", "neues-passwort").status_code == 200


def test_own_password_change(logged_in, env):
    r = logged_in.post(
        "/api/me/password", json={"current": "falsch-falsch", "password": "neues-passwort"}
    )
    assert r.status_code == 400
    r = logged_in.post(
        "/api/me/password", json={"current": "geheim-genug", "password": "neues-passwort"}
    )
    assert r.status_code == 200
    # Diese Session bleibt angemeldet
    assert logged_in.get("/api/me").status_code == 200
    store = UserStore(env.data_dir / "users.json")
    assert store.verify("admin", "neues-passwort") is not None
    assert store.verify("admin", "geheim-genug") is None


def test_legacy_user_file_is_admin(tmp_path):
    path = tmp_path / "users.json"
    path.write_text(json.dumps({"alt": "$2b$04$abc"}), encoding="utf-8")
    acc = UserStore(path).load()["alt"]
    assert acc.admin and acc.hash == "$2b$04$abc" and acc.ver == 0


def test_frontend_pages_match_backend():
    import re

    js = (ROOT / "web" / "src" / "lib" / "pages.js").read_text(encoding="utf-8")
    # nur die Liste `pages`; die Raum-Reiter hängen alle am Recht `rooms`
    listed = js.split("export const pages = [", 1)[1].split("];", 1)[0]
    keys = tuple(re.findall(r"key: '([a-z]+)'", listed))
    assert list(keys) == PAGES


def test_own_layout_is_saved_per_user(logged_in, env):
    order = ["Strompreis", "Jetzt", "Strompreis", "Phasen"]
    assert logged_in.put("/api/me/layout/energy", json={"order": order}).status_code == 200
    # doppelte Schlüssel nur einmal
    assert logged_in.get("/api/me").json()["layout"] == {
        "energy": ["Strompreis", "Jetzt", "Phasen"]
    }

    assert logged_in.put("/api/me/layout/gibtsnicht", json={"order": []}).status_code == 404
    assert logged_in.put("/api/me/layout/energy", json={"order": ["x" * 81]}).status_code == 422
    assert logged_in.put("/api/me/layout/energy", json={"order": ["x"] * 61}).status_code == 422

    # andere Benutzer sehen ihre eigene Anordnung
    logged_in.post("/api/logout")
    assert login(logged_in, "kind", "auch-geheim").status_code == 200
    assert logged_in.get("/api/me").json()["layout"] == {}
    logged_in.post("/api/logout")
    assert login(logged_in, "admin", "geheim-genug").status_code == 200

    assert logged_in.delete("/api/me/layout/energy").status_code == 200
    assert logged_in.get("/api/me").json()["layout"] == {}


def test_layout_goes_with_deleted_user(client, env):
    assert login(client, "kind", "auch-geheim").status_code == 200
    client.put("/api/me/layout/pets", json={"order": ["Moxxi", "Beanti"]})
    client.post("/api/logout")
    assert login(client, "admin", "geheim-genug").status_code == 200
    assert client.delete("/api/users/kind").status_code == 200
    assert "kind" not in json.loads((env.data_dir / "layouts.json").read_text(encoding="utf-8"))


def test_layout_needs_login(client):
    assert client.put("/api/me/layout/energy", json={"order": []}).status_code == 401
