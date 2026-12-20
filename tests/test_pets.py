from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from homedash.app import create_app
from homedash.config import DashboardConfig
from homedash.pets import MIN_AWAY_S, Pets, PetStore, outings, samples

T0 = datetime(2026, 12, 1, 8, 0).astimezone()
HOME = (0.0, 0.0)

CFG = DashboardConfig(
    modules={
        "pets": {
            "entities": {
                "pets": [
                    {"name": "Rex", "kind": "dog", "tracker": "device_tracker.your_tracker"},
                    {"name": "Mia", "kind": "cat", "presence": "binary_sensor.your_cat"},
                ]
            }
        }
    }
)


def at(minutes: float) -> str:
    return (T0 + timedelta(minutes=minutes)).isoformat()


def flap(*changes):
    return [{"s": s, "t": at(m)} for m, s in changes]


def gps(*points):
    """(Minute, Zustand, lat, lng) → Verlaufszeilen mit Attributen"""
    return [
        {"s": s, "t": at(m), "a": {"latitude": la, "longitude": lo, "gps_accuracy": 5}}
        for m, s, la, lo in points
    ]


def test_flap_outings_merge_and_skip():
    rows = flap(
        (0, "on"),
        (10, "off"),  # hinaus
        (40, "on"),
        (41, "off"),  # eine Minute drinnen: gehört noch dazu
        (70, "on"),
        (80, "unavailable"),  # ändert nichts
        (90, "on"),
        (100, "off"),  # Nase hinaus, zu kurz
        (100.5, "on"),
        (200, "off"),  # läuft noch
    )
    done, open_start = outings(samples(rows, tracker=False), tracker=False)
    assert [(o["e"] - o["s"]) / 60 for o in done] == [60]
    assert open_start == pytest.approx((T0 + timedelta(minutes=200)).timestamp())


def test_tracker_walk_and_car_trip():
    rows = gps(
        (0, "home", *HOME),
        (10, "not_home", 0.005, 0.0),  # ~0,56 km
        (20, "not_home", 0.01, 0.0),
        (30, "home", *HOME),
        (60, "not_home", 0.01, 0.0),
        (70, "not_home", 0.2, 0.0),  # 21 km in 10 Minuten: Auto
        (200, "home", *HOME),
    )
    done, open_start = outings(samples(rows, tracker=True), tracker=True)
    assert open_start is None
    walk, trip = done
    assert walk["km"] == pytest.approx(2.22, abs=0.02) and "car" not in walk
    assert trip["car"] is True and trip["km"] > 40


def test_short_gps_jump_is_no_walk():
    rows = gps((0, "home", *HOME), (5, "not_home", 0.002, 0.0), (6, "home", *HOME))
    assert MIN_AWAY_S > 60
    assert outings(samples(rows, tracker=True), tracker=True) == ([], None)


class History:
    """Verlauf wie HA ihn liefert: ab dem Stand zum Beginn des Fensters"""

    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    async def __call__(self, ids, start, end, attributes=False):
        self.calls.append((ids[0], start, attributes))
        rows = self.rows.get(ids[0], [])
        before = [r for r in rows if datetime.fromisoformat(r["t"]) <= start]
        inside = [r for r in rows if start < datetime.fromisoformat(r["t"]) <= end]
        first = [{**before[-1], "t": start.isoformat()}] if before else []
        return {ids[0]: first + inside}


async def test_sync_keeps_outings_beyond_ha_history(tmp_path, fake_ha):
    cat = flap((0, "on"), (10, "off"), (40, "on"), (100, "off"))
    fake_ha.history = History({"binary_sensor.your_cat": cat})
    store = PetStore(tmp_path / "pets.json")
    pets = Pets(fake_ha, lambda: CFG, store)

    await pets.sync((T0 + timedelta(minutes=120)).timestamp())
    mia = next(
        p for p in pets.stats(30, (T0 + timedelta(minutes=120)).timestamp()) if p["name"] == "Mia"
    )
    assert len(mia["outings"]) == 1 and mia["open"] is not None
    # Tracker mit Positionen abgefragt, Klappe ohne
    assert {(eid, attrs) for eid, _, attrs in fake_ha.history.calls} == {
        ("device_tracker.your_tracker", True),
        ("binary_sensor.your_cat", False),
    }

    # HA hat den alten Verlauf vergessen; das Dashboard nicht, und der offene Ausflug endet
    fake_ha.history = History({"binary_sensor.your_cat": flap((0, "off"), (150, "on"))})
    pets = Pets(fake_ha, lambda: CFG, store)
    later = (T0 + timedelta(minutes=180)).timestamp()
    await pets.sync(later)
    mia = next(p for p in pets.stats(30, later) if p["name"] == "Mia")
    spans = [(o["e"] - o["s"]) / 60000 for o in mia["outings"]]
    assert spans == [30, 50] and mia["open"] is None
    assert mia["first"] == pytest.approx(T0.timestamp() * 1000, abs=1000)

    # Nochmal dasselbe Fenster: nichts doppelt
    await pets.sync(later + 60)
    assert len(pets.stats(30, later)[1]["outings"]) == 2


def test_stats_need_the_pets_page(env, fake_ha):
    fake_ha.history = History({})
    with TestClient(create_app(env, CFG, fake_ha)) as c:
        assert c.get("/api/pets/stats").status_code == 401
        c.post("/api/login", json={"username": "kind", "password": "auch-geheim"})
        r = c.get("/api/pets/stats?days=7")
        assert r.status_code == 200
        assert [p["source"] for p in r.json()["pets"]] == ["tracker", "flap"]
        assert c.get("/api/pets/stats?days=9999").status_code == 422
