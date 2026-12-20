"""Tiere: Ausflüge aus dem Verlauf von Katzenklappe und GPS-Tracker, dauerhaft gespeichert.

Home Assistant behält den Verlauf nur einige Tage (Recorder). Damit die Statistik weiter
zurückreicht, liest das Dashboard alle SYNC_S den Verlauf seit dem letzten Stand und schreibt
fertige Ausflüge nach data/pets.json: Beginn, Ende und beim Tracker die ungefähre Strecke –
keine Positionen.

Katzenklappe (``presence``): aus = draußen. Tracker: jeder Zustand außer ``home`` = unterwegs.
War der Tracker dabei schneller als CAR_KMH, war es eine Fahrt (Auto) und kein Spaziergang.
Kurze Lücken (Tracker kurz zuhause, Klappe prellt) werden zusammengezogen, sehr kurze Ausflüge
(GPS-Sprung, Nase hinaus) nicht gezählt. „Nicht verfügbar“ ändert nichts am letzten Stand.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from homedash.config import DashboardConfig
from homedash.ha import HomeAssistant
from homedash.setup import enabled

log = logging.getLogger("homedash.pets")

SYNC_S = 600
# Beim ersten Mal so weit zurück, wie HA den Verlauf meist noch hat
BACKFILL_S = 10 * 86400
# Kürzere Ausflüge zählen nicht, kürzere Pausen zuhause trennen keine Ausflüge
MIN_AWAY_S = 120
MERGE_S = 120
# Schneller als das zwischen zwei Positionen: im Auto
CAR_KMH = 20.0
# Positionen ungenauer als das (Meter) zählen nicht zur Strecke
MAX_ACCURACY_M = 100
KEEP_DAYS = 3 * 365
# Höchstens so weit zurück lässt sich die Statistik abfragen
MAX_DAYS = 366

UNKNOWN = {"unavailable", "unknown", "", None}


@dataclass
class Sample:
    t: float
    # True = draußen/unterwegs, None = kein Stand (nicht verfügbar)
    away: bool | None
    lat: float | None = None
    lng: float | None = None


def _ts(iso: str) -> float:
    return datetime.fromisoformat(iso).timestamp()


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def samples(rows: list[dict], tracker: bool) -> list[Sample]:
    """Verlaufszeilen ({s, t, a?}) → Stände; beim Tracker mit Position."""
    out = []
    for r in rows:
        s = r.get("s")
        away = None if s in UNKNOWN else (s != "home" if tracker else s == "off")
        lat = lng = None
        a = r.get("a") or {}
        acc = _num(a.get("gps_accuracy"))
        if tracker and (acc is None or acc <= MAX_ACCURACY_M):
            lat, lng = _num(a.get("latitude")), _num(a.get("longitude"))
        out.append(Sample(_ts(r["t"]), away, lat, lng))
    return out


def km_between(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Luftlinie in km (Haversine)."""
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = (
        math.sin((la2 - la1) / 2) ** 2
        + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    )
    return 2 * 6371.0 * math.asin(math.sqrt(min(1.0, h)))


def track(points: list[tuple[float, float, float]]) -> tuple[float, bool]:
    """(Strecke in km, war im Auto) aus (Zeit, lat, lng) – Positionen nur, wenn sie sich ändern."""
    km, car = 0.0, False
    prev: tuple[float, float, float] | None = None
    for p in points:
        if prev is None:
            prev = p
            continue
        if (p[1], p[2]) == (prev[1], prev[2]):
            continue
        d = km_between(prev[1:], p[1:])
        km += d
        dt = p[0] - prev[0]
        if dt >= 30 and d / (dt / 3600) > CAR_KMH:
            car = True
        prev = p
    return km, car


def outings(rows: list[Sample], tracker: bool) -> tuple[list[dict], float | None]:
    """Fertige Ausflüge [{s, e, km?, car?}] und Beginn eines laufenden (oder None)."""
    spans: list[list[float]] = []
    start: float | None = None
    away = False
    for r in rows:
        if r.away is None or r.away == away:
            continue
        away = r.away
        if away:
            start = r.t
        elif start is not None:
            spans.append([start, r.t])
            start = None
    # Kurze Pausen zusammenziehen, dann kurze Ausflüge weglassen
    merged: list[list[float]] = []
    for s, e in spans:
        if merged and s - merged[-1][1] < MERGE_S:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    if start is not None and merged and start - merged[-1][1] < MERGE_S:
        start = merged.pop()[0]
    done = []
    for s, e in merged:
        if e - s < MIN_AWAY_S:
            continue
        o: dict[str, Any] = {"s": round(s), "e": round(e)}
        if tracker:
            # Letzte Position vor dem Aufbruch (zuhause) bis zur ersten danach
            pts = [(r.t, r.lat, r.lng) for r in rows if r.lat is not None and r.t <= e]
            before = [p for p in pts if p[0] < s][-1:]
            km, car = track(before + [p for p in pts if p[0] >= s])
            o["km"] = round(km, 2)
            if car:
                o["car"] = True
        done.append(o)
    return done, start


class PetStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> dict[str, dict]:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError) as e:
            log.warning("pets.json nicht lesbar, beginne neu: %s", e)
            return {}

    def save(self, data: dict[str, dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, separators=(",", ":")), "utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)


def sources(cfg: DashboardConfig) -> list[dict]:
    """Tiere mit Klappe oder Tracker: {name, kind, entity, tracker}. Die Klappe hat Vorrang,
    weil der Tracker im Garten noch „zuhause“ meldet."""
    if not enabled(cfg, "pets"):
        return []
    mod = cfg.modules["pets"]
    out = []
    for p in mod.entities.get("pets") or []:
        if not isinstance(p, dict):
            continue
        presence, tracker = p.get("presence"), p.get("tracker")
        eid = presence or tracker
        if isinstance(eid, str) and eid:
            out.append(
                {
                    "name": p.get("name") or eid,
                    "kind": p.get("kind") or "",
                    "entity": eid,
                    "tracker": not presence,
                }
            )
    return out


class Pets:
    def __init__(self, ha: HomeAssistant, cfg: Callable[[], DashboardConfig], store: PetStore):
        self.ha = ha
        self.cfg = cfg
        self.store = store
        self.data = store.load()
        self.synced = 0.0
        self._lock = asyncio.Lock()

    @property
    def configured(self) -> bool:
        return bool(sources(self.cfg()))

    async def run(self) -> None:
        while True:
            try:
                await self.sync()
            except Exception as e:  # noqa: BLE001 – ein Fehler darf das Mitschreiben nicht beenden
                log.warning("Tier-Verlauf nicht gelesen: %s", e)
            await asyncio.sleep(SYNC_S)

    async def sync(self, now: float | None = None) -> None:
        async with self._lock:
            now = now or time.time()
            changed = False
            for src in sources(self.cfg()):
                changed |= await self._sync_one(src, now)
            if changed:
                self._trim(now)
                await asyncio.to_thread(self.store.save, self.data)
            self.synced = now

    async def fresh(self, max_age_s: float = 60) -> None:
        """Vor einer Abfrage nachlesen, wenn der letzte Stand älter ist."""
        if time.time() - self.synced > max_age_s:
            try:
                await self.sync()
            except Exception as e:  # noqa: BLE001 – dann eben der gespeicherte Stand
                log.warning("Tier-Verlauf nicht nachgelesen: %s", e)

    async def _sync_one(self, src: dict, now: float) -> bool:
        eid = src["entity"]
        rec = self.data.setdefault(eid, {"outings": []})
        cursor = rec.get("cursor") or now - BACKFILL_S
        start = datetime.fromtimestamp(cursor, UTC)
        end = datetime.fromtimestamp(now, UTC)
        hist = await self.ha.history([eid], start, end, attributes=src["tracker"])
        rows = samples(hist.get(eid, []), src["tracker"])
        if not rows:
            return False
        done, open_start = outings(rows, src["tracker"])
        known = rec["outings"]
        for o in done:
            if known and o["s"] - known[-1]["e"] < MERGE_S:
                last = known.pop()
                o = {**o, "s": last["s"]}
                if "km" in o:
                    o["km"] = round(o["km"] + last.get("km", 0), 2)
                    if last.get("car"):
                        o["car"] = True
            elif known and o["s"] <= known[-1]["s"]:
                continue  # schon gespeichert
            known.append(o)
        rec["first"] = rec.get("first") or round(rows[0].t)
        # Weiter ab dem Beginn eines laufenden Ausflugs, sonst ab jetzt
        rec["cursor"] = round(open_start if open_start is not None else now)
        rec["open"] = round(open_start) if open_start is not None else None
        return True

    def _trim(self, now: float) -> None:
        keep = now - KEEP_DAYS * 86400
        for rec in self.data.values():
            rec["outings"] = [o for o in rec["outings"] if o["e"] >= keep]

    def stats(self, days: int, now: float | None = None) -> list[dict]:
        """Je Tier die Ausflüge der letzten `days` Tage (Zeiten in ms); auswerten tut die Seite."""
        now = now or time.time()
        since = now - days * 86400
        out = []
        for src in sources(self.cfg()):
            rec = self.data.get(src["entity"]) or {}
            outs = [
                {**o, "s": o["s"] * 1000, "e": o["e"] * 1000}
                for o in rec.get("outings", [])
                if o["e"] >= since
            ]
            out.append(
                {
                    "name": src["name"],
                    "kind": src["kind"],
                    "source": "tracker" if src["tracker"] else "flap",
                    "first": (rec.get("first") or 0) * 1000 or None,
                    "open": rec["open"] * 1000 if rec.get("open") else None,
                    "outings": outs,
                }
            )
        return out
