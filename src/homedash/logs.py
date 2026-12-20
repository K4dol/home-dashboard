"""Protokoll der Dienste im LXC aus dem systemd-Journal (Einstellungen → Protokoll, nur Admins).
Der Dienstbenutzer liest es über die Gruppe systemd-journal (deploy/homedash.service)."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime

# Unit → Anzeige; nur diese dürfen gelesen werden
UNITS = {"homedash": "Dashboard", "go2rtc": "Kamera-Live"}
LEVELS = ("debug", "info", "warning", "error")
# So viele Zeilen holt eine Abfrage höchstens aus dem Journal, bevor nach Stufe gefiltert wird
SCAN = 5000
MAX_QUERY = 100
TIMEOUT_S = 10

# Zugriffslog von uvicorn und jede HA-Anfrage von httpx: Rauschen, außer man sucht danach
NOISE = r"(?!INFO:     |\S+ \S+ INFO httpx:)"
# 2026-11-22 14:44:18,355 INFO homedash.ha: Mit HA verbunden
PY = re.compile(
    r"^\d{4}-\d\d-\d\d [\d:,]+ (DEBUG|INFO|WARNING|ERROR|CRITICAL) ([\w.]+): (.*)$", re.DOTALL
)
# INFO:     192.0.2.10:0 - "GET /api/states HTTP/1.1" 200 OK
UVICORN = re.compile(r"^(DEBUG|INFO|WARNING|ERROR|CRITICAL):\s+(.*)$", re.DOTALL)
# 14:44:17.201 INF [rtsp] listen addr=127.0.0.1:8554
GO2RTC = re.compile(r"^[\d:.]+ (TRC|DBG|INF|WRN|ERR|FTL|PNC) (.*)$", re.DOTALL)
LEVEL = {
    "DEBUG": "debug", "INFO": "info", "WARNING": "warning", "ERROR": "error", "CRITICAL": "error",
    "TRC": "debug", "DBG": "debug", "INF": "info", "WRN": "warning", "ERR": "error",
    "FTL": "error", "PNC": "error",
}  # fmt: skip


class LogsError(Exception):
    pass


def _priority(p: str | None) -> str:
    # syslog: 0–3 Fehler, 4 Warnung, 5–6 Info, 7 Debug
    n = int(p) if p and p.isdigit() else 6
    return "error" if n <= 3 else "warning" if n == 4 else "debug" if n == 7 else "info"


def _message(raw) -> str:
    # Nicht-UTF-8-Text liefert journalctl als Byte-Liste
    if isinstance(raw, list):
        return bytes(raw).decode("utf-8", "replace")
    return raw or ""


def parse(lines: list[str]) -> list[dict]:
    """journalctl -o json → Einträge (älteste zuerst). Zeilen ohne Kopf (Traceback) hängen am
    Eintrag davor, wenn sie vom selben Prozess kurz danach kommen."""
    out: list[dict] = []
    last_pid = None
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        msg = _message(rec.get("MESSAGE")).rstrip()
        ts = int(rec.get("__REALTIME_TIMESTAMP", "0")) / 1e6
        pid = rec.get("_PID")
        ident = rec.get("SYSLOG_IDENTIFIER") or ""
        if m := PY.match(msg):
            entry = {"level": LEVEL[m[1]], "source": m[2], "text": m[3]}
        elif m := UVICORN.match(msg):
            entry = {"level": LEVEL[m[1]], "source": "uvicorn", "text": m[2]}
        elif m := GO2RTC.match(msg):
            entry = {"level": LEVEL[m[1]], "source": "go2rtc", "text": m[2]}
        elif ident == "systemd":
            entry = {"level": _priority(rec.get("PRIORITY")), "source": "systemd", "text": msg}
        elif out and pid == last_pid and ts - out[-1]["ts"] < 2:
            out[-1]["text"] += "\n" + msg
            continue
        else:
            entry = {"level": _priority(rec.get("PRIORITY")), "source": ident, "text": msg}
        entry["ts"] = ts
        entry["time"] = datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")
        out.append(entry)
        last_pid = pid
    return out


def pattern(quiet: bool, query: str) -> str | None:
    """Regulärer Ausdruck für journalctl --grep (PCRE2)"""
    head = "^" + NOISE if quiet else ""
    text = ".*" + re.escape(query) if query else ""
    return head + text or None


async def journal(unit: str, limit: int, level: str = "info", quiet: bool = True, query: str = ""):
    """Die letzten `limit` Einträge ab `level`, neueste zuerst."""
    if unit not in UNITS:
        raise LogsError("Unbekannter Dienst.")
    # -r: mit --grep liefert journalctl 257 sonst neueste zuerst, ohne älteste zuerst
    args = ["journalctl", "-u", unit, "-r", "-n", str(SCAN), "-o", "json", "--no-pager"]
    args += ["--output-fields=MESSAGE,PRIORITY,SYSLOG_IDENTIFIER,_PID"]
    if grep := pattern(quiet, query[:MAX_QUERY]):
        args += ["--case-sensitive=false", "--grep", grep]
    try:
        proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        out, err = await asyncio.wait_for(proc.communicate(), TIMEOUT_S)
    except FileNotFoundError as e:
        raise LogsError("Kein systemd-Journal auf diesem Rechner.") from e
    except TimeoutError as e:
        proc.kill()
        raise LogsError("Das Journal antwortet nicht.") from e
    # Ohne Treffer beendet sich journalctl --grep mit 1, ohne etwas auszugeben
    if proc.returncode not in (0, 1) or (proc.returncode == 1 and not grep):
        raise LogsError(err.decode("utf-8", "replace").strip()[:200] or "Journal nicht lesbar.")
    if not out and b"not seeing messages" in err:
        raise LogsError("Kein Zugriff aufs Journal: dem Dienst fehlt die Gruppe systemd-journal.")
    floor = LEVELS.index(level)
    entries = parse(out.decode("utf-8", "replace").splitlines()[::-1])
    entries = [e for e in entries if LEVELS.index(e["level"]) >= floor]
    for e in entries:
        del e["ts"]
    return entries[::-1][:limit]
