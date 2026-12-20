from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from homedash.app import create_app
from homedash.config import DashboardConfig, VacuumConfig
from homedash.ha import slim
from homedash.policy import Policy
from homedash.setup import access
from homedash.vacuum import activity
from tests.conftest import CFG, FakeHA

VAC = "vacuum.robo"
VCFG = VacuumConfig(
    entity=VAC,
    settings={"select.robo_mode": "mopping_after_sweeping", "number.robo_area": 10},
    options={
        "suction": {
            "max": {"select.robo_suction": "turbo", "switch.robo_max": True},
            "quiet": {"select.robo_suction": "quiet", "switch.robo_max": False},
        },
        "route": {"deep": {"select.robo_route": "deep"}, "quick": {"select.robo_route": "quick"}},
    },
)


def state(eid, value, **attrs):
    return {"entity_id": eid, "state": value, "attributes": attrs}


@pytest.fixture
def vac_ha():
    cfg = CFG.model_copy(update={"vacuum": {"og": VCFG}})
    ha = FakeHA(Policy(*access(cfg)))
    ha.states.update(
        {
            VAC: state(
                VAC,
                "docked",
                selected_map="Map 1",
                rooms={"Map 1": [{"id": i, "name": f"R{i}"} for i in (1, 2, 3, 5)]},
                cleaning_sequence=[1, 5, 2, 3],
            ),
            "select.robo_mode": state("select.robo_mode", "mopping_after_sweeping"),
            "number.robo_area": state("number.robo_area", "10.0"),
            "select.robo_suction": state("select.robo_suction", "turbo"),
            "switch.robo_max": state("switch.robo_max", "off"),
            "select.robo_route": state("select.robo_route", "deep"),
        }
    )
    return ha, cfg


@pytest.fixture
def vac(env, vac_ha):
    ha, cfg = vac_ha
    with TestClient(create_app(env, cfg, ha)) as c:
        r = c.post("/api/login", json={"username": "admin", "password": "geheim-genug"})
        assert r.status_code == 200
        yield c, ha


def services(ha):
    return [
        (c["domain"], c["service"], c["target"]["entity_id"], c["service_data"]) for c in ha.calls
    ]


def test_rooms_only_changed_settings_then_segments_in_order(vac):
    c, ha = vac
    r = c.post("/api/vacuum/og/clean", json={"rooms": [3, 2, 5], "options": {"route": "quick"}})
    assert r.status_code == 200
    assert r.json()["rooms"] == [5, 2, 3]
    assert services(ha) == [
        ("switch", "turn_on", ["switch.robo_max"], {}),
        ("select", "select_option", ["select.robo_route"], {"option": "quick"}),
        ("dreame_vacuum", "vacuum_clean_segment", [VAC], {"segments": [5, 2, 3]}),
    ]


def test_whole_home_with_quiet_suction(vac):
    c, ha = vac
    r = c.post("/api/vacuum/og/clean", json={"options": {"suction": "quiet"}})
    assert r.status_code == 200
    assert services(ha) == [
        ("select", "select_option", ["select.robo_suction"], {"option": "quiet"}),
        ("vacuum", "start", [VAC], {}),
    ]


@pytest.mark.parametrize(
    "body",
    [
        {"rooms": [9]},
        {"rooms": []},
        {"options": {"suction": "turbo"}},
        {"options": {"entity_id": "max"}},
    ],
)
def test_rejects_unknown_rooms_and_options(vac, body):
    c, ha = vac
    assert c.post("/api/vacuum/og/clean", json=body).status_code == 409
    assert ha.calls == []


def test_rejects_while_cleaning(vac):
    c, ha = vac
    ha.states[VAC]["state"] = "cleaning"
    r = c.post("/api/vacuum/og/clean", json={})
    assert r.status_code == 409
    assert "unterwegs" in r.json()["detail"]
    assert ha.calls == []


def test_needs_login_and_config(client, env, fake_ha):
    assert client.post("/api/vacuum/og/clean", json={}).status_code == 401
    with TestClient(create_app(env, DashboardConfig(**CFG.model_dump()), fake_ha)) as c:
        c.post("/api/login", json={"username": "admin", "password": "geheim-genug"})
        assert c.post("/api/vacuum/og/clean", json={}).status_code == 404


def test_unknown_vacuum(vac):
    c, ha = vac
    assert c.post("/api/vacuum/eg/clean", json={}).status_code == 404
    assert ha.calls == []


def test_slim_hides_token_urls():
    s = slim(
        state(
            "camera.map",
            "x",
            rooms={"1": {"name": "Bad"}},
            wifi_map_picture="/api/camera_wifi_map_proxy/camera.map?token=abc",
            obstacle_picture={"1: Obstacle": "/api/camera_map_obstacle_proxy/x?token=abc"},
        )
    )
    assert s["attributes"] == {"rooms": {"1": {"name": "Bad"}}}


@pytest.fixture
def vac_excluding(env, vac_ha):
    ha, cfg = vac_ha
    cfg = cfg.model_copy(update={"vacuum": {"og": VCFG.model_copy(update={"exclude": [3, 5]})}})
    with TestClient(create_app(env, cfg, ha)) as c:
        c.post("/api/login", json={"username": "admin", "password": "geheim-genug"})
        yield c, ha


def test_whole_home_skips_excluded_rooms(vac_excluding):
    c, ha = vac_excluding
    r = c.post("/api/vacuum/og/clean", json={})
    assert r.status_code == 200
    assert services(ha)[-1] == (
        "dreame_vacuum",
        "vacuum_clean_segment",
        [VAC],
        {"segments": [1, 2]},
    )


def test_excluded_room_rejected(vac_excluding):
    c, ha = vac_excluding
    assert c.post("/api/vacuum/og/clean", json={"rooms": [1, 3]}).status_code == 409
    assert ha.calls == []


NOW = datetime(2026, 12, 18, 14, 0, tzinfo=UTC)


def _ago(**kw):
    return (NOW - timedelta(**kw)).isoformat()


@pytest.mark.parametrize(
    ("value", "attrs", "changed", "expected"),
    [
        ("cleaning", {}, _ago(minutes=5), "cleaning"),
        ("returning", {}, _ago(hours=1), "returning"),
        # Dreame-Verbindung weg: der letzte Zustand bleibt stehen
        ("cleaning", {}, _ago(hours=4), "stale"),
        ("cleaning", {}, None, "cleaning"),
        ("paused", {}, _ago(hours=5), "paused"),
        ("error", {}, _ago(hours=5), "error"),
        # Auftrag angenommen, macht sich in der Station fertig
        ("docked", {"started": True}, _ago(minutes=2), "preparing"),
        ("docked", {"started": True}, _ago(hours=1), None),
        ("docked", {"started": False}, _ago(minutes=2), None),
        ("docked", {"started": True}, None, None),
        ("idle", {}, _ago(minutes=2), None),
        ("unavailable", {}, _ago(minutes=2), None),
    ],
)
def test_activity(value, attrs, changed, expected):
    s = {**state(VAC, value, **attrs), "last_changed": changed, "last_updated": changed}
    assert activity(s, NOW) == expected


def test_rejects_while_preparing_in_station(vac):
    c, ha = vac
    now = datetime.now(UTC).isoformat()
    ha.states[VAC].update(last_changed=now, last_updated=now)
    ha.states[VAC]["attributes"]["started"] = True
    r = c.post("/api/vacuum/og/clean", json={})
    assert r.status_code == 409
    assert "Station" in r.json()["detail"]
    assert ha.calls == []


def test_rejects_frozen_state_with_hint(vac):
    c, ha = vac
    old = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    ha.states[VAC].update(state="cleaning", last_changed=old, last_updated=old)
    r = c.post("/api/vacuum/og/clean", json={})
    assert r.status_code == 409
    assert "Dreame" in r.json()["detail"]
    assert ha.calls == []
