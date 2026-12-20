import json

from homedash import logs
from homedash.logs import parse, pattern

from .test_camera import login


def rec(msg, pid="10", ts=1_795_378_514.8, ident="python", prio="6"):
    return json.dumps(
        {
            "MESSAGE": msg,
            "_PID": pid,
            "__REALTIME_TIMESTAMP": str(int(ts * 1e6)),
            "SYSLOG_IDENTIFIER": ident,
            "PRIORITY": prio,
        }
    )


def test_parse_levels_and_sources():
    out = parse(
        [
            rec("2026-11-22 14:44:18,355 INFO homedash.ha: Mit HA verbunden"),
            rec("2026-11-22 14:44:19,000 WARNING homedash.push: Push fehlgeschlagen"),
            rec('INFO:     1.2.3.4:0 - "GET /api/states HTTP/1.1" 200 OK'),
            rec("14:44:17.201 WRN [rtsp] Verbindung weg", ident="go2rtc"),
            rec("homedash.service: Failed with result 'timeout'.", ident="systemd", prio="3"),
            rec([72, 105, 255], pid="12"),
        ]
    )
    assert [(e["level"], e["source"]) for e in out] == [
        ("info", "homedash.ha"),
        ("warning", "homedash.push"),
        ("info", "uvicorn"),
        ("warning", "go2rtc"),
        ("error", "systemd"),
        ("info", "python"),
    ]
    assert out[0]["text"] == "Mit HA verbunden"
    assert out[5]["text"] == "Hi�"


def test_parse_joins_traceback():
    out = parse(
        [
            rec("2026-11-22 11:10:08,000 ERROR uvicorn.error: Exception in ASGI application"),
            rec("Traceback (most recent call last):"),
            rec('  File "app.py", line 594, in live'),
            rec("starlette.websockets.WebSocketDisconnect", ts=1_795_378_515.5),
            rec("später, anderer Prozess", pid="11", ts=1_795_378_515.6),
        ]
    )
    assert len(out) == 2
    assert out[0]["level"] == "error"
    assert out[0]["text"].endswith("in live\nstarlette.websockets.WebSocketDisconnect")


def test_pattern():
    assert pattern(False, "") is None
    assert pattern(True, "").startswith("^(?!")
    assert pattern(False, "a.b") == r".*a\.b"


def test_logs_only_for_admins(client):
    login(client, "kind", "auch-geheim")
    assert client.get("/api/logs").status_code == 403


def test_logs_only_known_units(client, monkeypatch):
    async def fake(unit, limit, level, quiet, q):
        return [{"level": "info", "source": "x", "text": unit, "time": "t"}]

    monkeypatch.setattr("homedash.app.journal", fake)
    login(client, "admin", "geheim-genug")
    assert client.get("/api/logs?unit=sshd").status_code == 400
    assert client.get("/api/logs?level=trace").status_code == 400
    r = client.get("/api/logs?unit=go2rtc").json()
    assert r["units"] == logs.UNITS
    assert r["entries"][0]["text"] == "go2rtc"
