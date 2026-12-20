from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from homedash.app import create_app
from homedash.config import PlantConfig
from homedash.plants import DRY_FOR_S, KIND, Plants, PlantStore

from .conftest import CFG

OLIVE = PlantConfig(id="olive", name="Olivenbaum", moisture="sensor.soil_1")
T0 = datetime(2026, 12, 1, 10, 0).astimezone()


@pytest.fixture
def plants(tmp_path, fake_ha):
    notes = []

    async def notify(kind, payload):
        notes.append((kind, payload))
        return 1

    p = Plants(fake_ha, [OLIVE], PlantStore(tmp_path / "plants.json"), notify)
    p.notes = notes
    return p


def soil(plants, value):
    plants.ha.states["sensor.soil_1"] = {"entity_id": "sensor.soil_1", "state": str(value)}


async def test_no_threshold_no_message(plants):
    soil(plants, 5)
    await plants.check(T0)
    await plants.check(T0 + timedelta(hours=2))
    assert plants.notes == []


async def test_dry_after_half_hour_then_once_a_day(plants):
    plants.set_threshold("olive", 20)
    soil(plants, 18)
    await plants.check(T0)
    assert plants.notes == [], "erst nach einer halben Stunde am Stück"
    await plants.check(T0 + timedelta(seconds=DRY_FOR_S))
    kind, note = plants.notes[0]
    assert kind == KIND and note["title"] == "Olivenbaum gießen" and "18 %" in note["body"]
    await plants.check(T0 + timedelta(hours=3))
    assert len(plants.notes) == 1, "höchstens eine Meldung am Tag"
    # Nächster Tag, noch trocken: Erinnerung erst ab 8 Uhr
    await plants.check(T0 + timedelta(hours=17))  # 03:00
    assert len(plants.notes) == 1
    await plants.check(T0 + timedelta(hours=22))  # 08:00
    assert len(plants.notes) == 2


async def test_short_dip_and_watering_reset(plants):
    plants.set_threshold("olive", 20)
    soil(plants, 0)  # Ausreißer beim Neustart der Station
    await plants.check(T0)
    soil(plants, 26)
    await plants.check(T0 + timedelta(minutes=1))
    soil(plants, 19)
    await plants.check(T0 + timedelta(minutes=20))
    await plants.check(T0 + timedelta(minutes=40))
    assert plants.notes == [], "der Ausreißer zählt nicht zur halben Stunde"
    await plants.check(T0 + timedelta(minutes=50))
    assert len(plants.notes) == 1
    # Knapp über der Schwelle ist noch nicht gegossen, deutlich darüber schon
    soil(plants, 22)
    await plants.check(T0 + timedelta(hours=1))
    assert plants.state["olive"].dry
    soil(plants, 40)
    await plants.check(T0 + timedelta(hours=2))
    assert not plants.state["olive"].dry


async def test_no_message_at_night(plants):
    plants.set_threshold("olive", 20)
    soil(plants, 10)
    night = datetime(2026, 12, 1, 22, 0).astimezone()
    await plants.check(night)
    await plants.check(night + timedelta(hours=1))
    assert plants.notes == [] and plants.state["olive"].dry
    await plants.check(night + timedelta(hours=10))  # 08:00
    assert len(plants.notes) == 1


def test_threshold_survives_restart(plants, tmp_path, fake_ha):
    plants.set_threshold("olive", 25)
    again = Plants(fake_ha, [OLIVE], PlantStore(tmp_path / "plants.json"))
    assert again.overview()[0]["water_below"] == 25
    with pytest.raises(KeyError):
        plants.set_threshold("kaktus", 10)


def test_api_needs_page_and_control(env, fake_ha):
    cfg = CFG.model_copy(update={"plants": [OLIVE]})
    with TestClient(create_app(env, cfg, fake_ha)) as c:
        c.post("/api/login", json={"username": "kind", "password": "auch-geheim"})
        assert c.get("/api/plants").status_code == 403
    with TestClient(create_app(env, cfg, fake_ha)) as c:
        c.post("/api/login", json={"username": "admin", "password": "geheim-genug"})
        assert c.get("/api/plants").json()["plants"][0]["water_below"] is None
        r = c.put("/api/plants/olive", json={"water_below": 22})
        assert r.json()["water_below"] == 22
        assert c.put("/api/plants/olive", json={"water_below": 0}).status_code == 422
        assert c.put("/api/plants/kaktus", json={"water_below": 10}).status_code == 404
        assert c.put("/api/plants/olive", json={"water_below": None}).json()["water_below"] is None
        kinds = [e["kind"] for e in c.get("/api/push").json()["events"]]
        assert KIND in kinds
