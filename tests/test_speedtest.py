import time
from datetime import UTC, datetime

import httpx
import pytest

from homedash.speedtest import RunRefused, Speedtest, result, stats

from .test_lan import mock


def iso(ago_s: float) -> str:
    return datetime.fromtimestamp(time.time() - ago_s, UTC).isoformat()


def naive(ago_s: float) -> str:
    """So liefert v1 die Zeit: ohne Zone, in UTC"""
    return datetime.fromtimestamp(time.time() - ago_s, UTC).strftime("%Y-%m-%d %H:%M:%S")


def row(id_, ago_s, status="completed", down=27_432_500, up=8_176_250, ping=25.4, **kw):
    return {
        "id": id_,
        "ping": ping,
        "download": down,
        "upload": up,
        "download_bits": down and down * 8,
        "upload_bits": up * 8,
        "healthy": kw.get("healthy", True),
        "status": status,
        "scheduled": True,
        "created_at": naive(ago_s),
        "data": {
            "isp": "Magenta",
            "ping": {"jitter": 1.5},
            "packetLoss": 0,
            "server": {"name": "netcup GmbH", "location": "Frankfurt"},
            "result": {"url": "https://www.speedtest.net/result/c/x"},
        },
    }


def test_result_from_v1_and_old_api():
    r = result(row(1, 60))
    assert abs(r["t"] / 1000 - (time.time() - 60)) < 2, "Zeit ohne Zone ist UTC"
    assert r["down"] == pytest.approx(219.46) and r["up"] == pytest.approx(65.41)
    assert r["server"] == "netcup GmbH" and r["jitter"] == 1.5 and r["loss"] == 0
    # Alte offene Schnittstelle: schon Mbit/s, kein status
    old = result(
        {
            "id": 2,
            "download": 219.46,
            "upload": 65.41,
            "ping": 25.3,
            "failed": False,
            "server_name": "netcup GmbH",
            "created_at": iso(60),
        }
    )
    assert old["down"] == 219.46 and old["status"] == "completed"


def test_stats_only_completed():
    rs = [
        result(row(1, 900, down=10e6)),
        result(row(2, 600, down=20e6, healthy=False)),
        result(row(3, 300, status="failed", down=None)),
    ]
    s = stats(rs)
    assert s["count"] == 2 and s["failed"] == 1 and s["unhealthy"] == 1
    assert s["down"]["min"] == 80 and s["down"]["max"] == 160 and s["down"]["avg"] == 120


async def test_history_pages_and_running():
    pages = {1: [row(1, 3 * 86400), row(2, 3600)], 2: [row(3, 60)]}

    def results(req: httpx.Request):
        if req.url.params.get("sort") == "-created_at":
            return httpx.Response(200, json={"data": [row(4, 30, status="running"), row(3, 60)]})
        p = int(req.url.params["page[number]"])
        return httpx.Response(200, json={"data": pages[p], "meta": {"last_page": 2}})

    seen = []
    st = Speedtest("http://st.invalid", "tok")
    st._c = mock({"/api/v1/results": results}, seen)
    data = await st.snapshot(1)
    assert [r["id"] for r in data["results"]] == [2, 3], "nur der gewählte Zeitraum"
    assert data["running"] and data["latest"]["id"] == 3
    assert data["stats"]["count"] == 2
    assert {m for m, *_ in seen} == {"GET"}

    with pytest.raises(RunRefused, match="läuft schon"):
        await st.run()


async def test_without_token_only_latest():
    old = {
        "data": {
            "id": 9,
            "download": 100.0,
            "upload": 40.0,
            "ping": 20,
            "failed": False,
            "created_at": iso(60),
        }
    }
    st = Speedtest("http://st.invalid", "")
    st._c = mock({"/api/speedtest/latest": old})
    data = await st.snapshot(7)
    assert data["latest"]["down"] == 100 and data["results"] == [] and data["stats"] is None
    with pytest.raises(RunRefused, match="Token"):
        await st.run()


async def test_run_once_then_wait():
    seen = []
    st = Speedtest("http://st.invalid", "tok")
    st._c = mock(
        {
            "/api/v1/results": {"data": [row(1, 3600)]},
            "/api/v1/speedtests/run": lambda _: httpx.Response(201, json={"data": {"id": 2}}),
        },
        seen,
    )
    assert await st.run() == {"started": True}
    assert ("POST", "/api/v1/speedtests/run") in [(m, p) for m, p, _ in seen]
    with pytest.raises(RunRefused, match="warten"):
        await st.run()


async def test_rejected_token_is_a_message():
    st = Speedtest("http://st.invalid", "tok")
    st._c = mock({"/api/v1/results": lambda _: httpx.Response(401)})
    assert "lehnt den Zugang ab" in (await st.snapshot(7))["error"]
