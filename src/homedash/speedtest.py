"""Internet-Geschwindigkeit: Speedtest Tracker (Messungen, Verlauf, Test starten).

Ohne Token gibt der Tracker nur das letzte Ergebnis heraus (alte, offene Schnittstelle). Mit
einem API-Token („Read Results“, für den Knopf zusätzlich „Run Speedtest“) kommen Verlauf und
Statistik dazu. Das Einzige, was hier nicht nur liest, ist der Start eines Tests.
"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta

import httpx

from homedash.lan import Cached, client, get_json, log, missing, num

# Zeiträume der Seite in Tagen
RANGES = (1, 7, 30, 90)
# Seitengröße heißt page[size] (höchstens 500), nicht per.page wie in der Doku
PAGE = 500
MAX_PAGES = 20
# Solange gilt ein Test als laufend; bleibt einer hängen, darf trotzdem neu gemessen werden
RUNNING = {"waiting", "started", "checking", "running", "benchmarking"}
STUCK_S = 15 * 60
# Zwischen zwei Starts vom Dashboard mindestens so lange warten
RUN_GAP_S = 5 * 60


class RunRefused(Exception):
    """Test nicht gestartet; Text ist für die Anzeige."""


def _ms(v) -> int | None:
    """v1 liefert „2026-10-27 16:06:01“ ohne Zone, gemeint ist UTC"""
    if not v:
        return None
    try:
        t = datetime.fromisoformat(str(v))
    except ValueError:
        return None
    return int((t if t.tzinfo else t.replace(tzinfo=UTC)).timestamp() * 1000)


def _mbit(r: dict, key: str) -> float | None:
    """v1: download_bits in Bit/s, download in Byte/s; alte Schnittstelle schon in Mbit/s."""
    bits = num(r.get(f"{key}_bits"))
    if bits is not None:
        return bits / 1e6
    raw = num(r.get(key))
    if raw is None:
        return None
    return raw * 8 / 1e6 if "status" in r else raw


def result(r: dict) -> dict:
    data = r.get("data") if isinstance(r.get("data"), dict) else {}
    server = data.get("server") or {}
    status = r.get("status") or ("failed" if r.get("failed") else "completed")
    return {
        "id": r.get("id"),
        "t": _ms(r.get("created_at")),
        "status": status,
        "down": _mbit(r, "download"),
        "up": _mbit(r, "upload"),
        "ping": num(r.get("ping")),
        "jitter": num((data.get("ping") or {}).get("jitter")),
        "loss": num(data.get("packetLoss")),
        "healthy": r.get("healthy"),
        "scheduled": bool(r.get("scheduled")),
        "server": server.get("name") or r.get("server_name"),
        "location": server.get("location"),
        "isp": data.get("isp"),
        "link": (data.get("result") or {}).get("url") or r.get("url"),
    }


def _stat(vals: list[float]) -> dict:
    if not vals:
        return {"avg": None, "min": None, "max": None}
    return {"avg": sum(vals) / len(vals), "min": min(vals), "max": max(vals)}


def stats(results: list[dict]) -> dict:
    ok = [r for r in results if r["status"] == "completed"]
    return {
        "count": len(ok),
        "failed": sum(r["status"] == "failed" for r in results),
        "unhealthy": sum(r["healthy"] is False for r in ok),
        **{
            k: _stat([r[k] for r in ok if r[k] is not None])
            for k in ("down", "up", "ping", "jitter")
        },
    }


def _running(r: dict | None) -> bool:
    return bool(
        r and r["status"] in RUNNING and r["t"] and time.time() * 1000 - r["t"] < STUCK_S * 1000
    )


class Speedtest:
    def __init__(self, url: str, token: str, verify: bool = False):
        self.configured = bool(url)
        self.token = token.strip()
        self._c = (
            client(
                url,
                verify,
                headers={"Accept": "application/json"}
                | ({"Authorization": f"Bearer {self.token}"} if self.token else {}),
            )
            if url
            else None
        )
        self.recent = Cached(self._recent, ttl=10)
        self.history = {d: Cached(lambda d=d: self._history(d), ttl=300) for d in RANGES}
        self._lock = asyncio.Lock()
        self._started = 0.0

    async def close(self) -> None:
        if self._c is not None:
            await self._c.aclose()

    async def snapshot(self, days: int) -> dict:
        if not self.configured:
            return missing("SPEEDTEST_URL")
        if days not in RANGES:
            days = 7
        recent, hist = await asyncio.gather(self.recent.get(), self.history[days].get())
        if "error" in recent:
            return recent
        results = hist.get("results", [])
        done = [r for r in recent["results"] if r["status"] not in RUNNING]
        return {
            "token": bool(self.token),
            "days": days,
            "latest": done[0] if done else None,
            "running": _running(recent["results"][0] if recent["results"] else None),
            "results": results,
            "stats": stats(results) if self.token else None,
            "history_error": hist.get("error"),
        }

    async def latest(self) -> dict | None:
        """Letzte fertige Messung (für Plugins); ohne Tracker None, Fehler als {"error": …}"""
        if not self.configured:
            return None
        recent = await self.recent.get()
        if "error" in recent:
            return recent
        return next((r for r in recent["results"] if r["status"] not in RUNNING), None)

    async def _recent(self) -> dict:
        if not self.token:
            body = await get_json(self._c, "Speedtest Tracker", "/api/speedtest/latest")
            r = body.get("data") if isinstance(body, dict) else None
            return {"results": [result(r)] if isinstance(r, dict) else []}
        body = await get_json(
            self._c,
            "Speedtest Tracker",
            "/api/v1/results",
            params={"sort": "-created_at", "page[size]": 5},
        )
        return {"results": [result(r) for r in body.get("data") or []]}

    async def _history(self, days: int) -> dict:
        if not self.token:
            return {"results": []}
        since = datetime.now(UTC) - timedelta(days=days)
        rows: list[dict] = []
        for page in range(1, MAX_PAGES + 1):
            body = await get_json(
                self._c,
                "Speedtest Tracker",
                "/api/v1/results",
                params={
                    "filter[start_at]": since.date().isoformat(),
                    "sort": "created_at",
                    "page[size]": PAGE,
                    "page[number]": page,
                },
            )
            rows += body.get("data") or []
            if page >= ((body.get("meta") or {}).get("last_page") or 1):
                break
        cut = since.timestamp() * 1000
        out = [result(r) for r in rows]
        return {"results": [r for r in out if r["t"] and r["t"] >= cut]}

    async def run(self) -> dict:
        if not self.configured or not self.token:
            raise RunRefused("Zum Messen braucht der Speedtest Tracker einen API-Token.")
        async with self._lock:
            if self._started and time.monotonic() - self._started < RUN_GAP_S:
                raise RunRefused("Gerade erst gestartet – bitte ein paar Minuten warten.")
            last = (await self.recent.get()).get("results") or [None]
            if _running(last[0]):
                raise RunRefused("Es läuft schon eine Messung.")
            try:
                r = await self._c.post("/api/v1/speedtests/run")
            except httpx.HTTPError as exc:
                raise RunRefused("Speedtest Tracker nicht erreichbar.") from exc
            if r.status_code in (401, 403):
                raise RunRefused("Der Token darf keine Messung starten („Run Speedtest“).")
            if r.status_code >= 400:
                log.warning("Speedtest Tracker antwortet %s auf den Start", r.status_code)
                raise RunRefused(f"Speedtest Tracker antwortet mit Fehler {r.status_code}.")
            self._started = time.monotonic()
            self.recent.clear()
            for c in self.history.values():
                c.clear()
            return {"started": True}
