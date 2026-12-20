from homedash.teslamate import TeslaMate, TeslaMateError, polylines


class FakeTeslaMate(TeslaMate):
    def __init__(self):
        super().__init__("postgresql://x@db.invalid/teslamate")
        self.asked = []

    async def overview(self):
        return {"car": {"name": "Auto"}}

    async def visited(self, days):
        self.asked.append(days)
        return {"lines": []}


def test_polylines_draw_each_stretch_once():
    # Zweimal dieselbe Strecke hin und zurück, dann ein Abzweig
    rows = [(1, 0, 0), (1, 0, 1), (1, 1, 1), (2, 1, 1), (2, 0, 1), (2, 0, 0), (2, -1, 0)]
    assert polylines(rows) == [[0, 0, 0, 1, 1, 0], [0, 0, -1, 0]]


def test_polylines_restart_per_drive():
    assert polylines([(1, 5, 5), (2, 7, 7), (2, 7, 8)]) == [[7, 7, 0, 1]]


async def test_not_configured():
    tm = TeslaMate("")
    try:
        await tm.overview()
    except TeslaMateError as exc:
        assert "nicht eingerichtet" in str(exc)
    else:
        raise AssertionError("ohne Adresse darf nichts geladen werden")


def test_local_zone_is_checked(monkeypatch):
    from homedash.teslamate import local_zone

    monkeypatch.setenv("TZ", "Europe/Berlin")
    assert local_zone() == "Europe/Berlin"
    monkeypatch.setenv("TZ", "Nowhere/x'; drop table drives; --")
    assert local_zone() == "UTC"
