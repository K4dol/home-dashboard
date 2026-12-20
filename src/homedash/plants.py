"""Pflanzen: Bodenfeuchte der Fühler (Ecowitt WH51) und Meldung zum Gießen.

Die Schwelle je Pflanze stellt man auf der Seite Pflanzen ein (data/plants.json); ohne Schwelle
gibt es keine Meldung – erst Daten sammeln, dann festlegen. Gemeldet wird, wenn die Erde
DRY_FOR_S am Stück unter der Schwelle liegt, und dann einmal am Tag, bis gegossen ist (Wert
mindestens HYSTERESIS Punkte über der Schwelle). Nachts nichts: was zwischen DAY_END und
DAY_START trocken wird, kommt morgens."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

from homedash.config import PlantConfig
from homedash.ha import HomeAssistant

log = logging.getLogger("homedash.plants")

KIND = "plants"
CHECK_S = 60
# So lange am Stück unter der Schwelle, bevor gemeldet wird (Ausreißer wie 0 % beim Neustart)
DRY_FOR_S = 1800
# Erst so viele Prozentpunkte über der Schwelle gilt die Pflanze als gegossen
HYSTERESIS = 5
DAY_START = "08:00"
DAY_END = "20:00"

Notify = Callable[[str, dict], Awaitable[int]]


class PlantState(BaseModel):
    # Melden unter diesem Wert (%); None = keine Meldung
    water_below: int | None = Field(None, ge=1, le=90)
    # Trocken gemeldet und noch nicht gegossen
    dry: bool = False
    # Tag der letzten Meldung (ISO), höchstens eine am Tag
    told: str | None = None


class PlantStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> dict[str, PlantState]:
        if not self.path.exists():
            return {}
        raw = json.loads(self.path.read_text("utf-8"))
        return {k: PlantState.model_validate(v) for k, v in raw.items()}

    def save(self, data: dict[str, PlantState]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        body = {k: v.model_dump() for k, v in data.items()}
        tmp.write_text(json.dumps(body, indent=2), "utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)


class Plants:
    def __init__(
        self,
        ha: HomeAssistant,
        plants: list[PlantConfig],
        store: PlantStore,
        notify: Notify | None = None,
    ):
        self.ha = ha
        self.plants = {p.id: p for p in plants}
        self.store = store
        self.notify = notify
        self.state = store.load()
        # Seit wann (Unix-Zeit) unter der Schwelle, nur im Speicher
        self._below: dict[str, float] = {}

    @property
    def configured(self) -> bool:
        return bool(self.plants)

    def overview(self) -> list[dict]:
        out = []
        for p in self.plants.values():
            s = self.state.get(p.id, PlantState())
            out.append({**p.model_dump(), "water_below": s.water_below, "dry": s.dry})
        return out

    def set_threshold(self, plant: str, value: int | None) -> dict:
        if plant not in self.plants:
            raise KeyError(plant)
        s = self.state.get(plant, PlantState())
        s = PlantState(water_below=value, dry=s.dry and value is not None, told=s.told)
        self.state[plant] = s
        self._below.pop(plant, None)
        self.store.save(self.state)
        return {"id": plant, "water_below": s.water_below, "dry": s.dry}

    def _moisture(self, plant: PlantConfig) -> float | None:
        raw = (self.ha.states.get(plant.moisture) or {}).get("state")
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    async def run(self) -> None:
        while True:
            try:
                await self.check(datetime.now().astimezone())
            except Exception as e:  # noqa: BLE001 – ein Fehler darf die Überwachung nicht beenden
                log.warning("Pflanzen nicht geprüft: %s", e)
            await asyncio.sleep(CHECK_S)

    async def check(self, now: datetime) -> None:
        changed = False
        for p in self.plants.values():
            s = self.state.get(p.id)
            if s is None or s.water_below is None:
                continue
            m = self._moisture(p)
            if m is None:
                continue
            if s.dry:
                if m >= s.water_below + HYSTERESIS:
                    log.info("%s gegossen: %s %%", p.name, m)
                    s.dry = False
                    changed = True
            elif m < s.water_below:
                since = self._below.setdefault(p.id, now.timestamp())
                if now.timestamp() - since >= DRY_FOR_S:
                    s.dry = True
                    changed = True
            else:
                self._below.pop(p.id, None)
            day = now.date().isoformat()
            if s.dry and s.told != day and DAY_START <= f"{now:%H:%M}" < DAY_END:
                s.told = day
                changed = True
                await self._send(p, m, s.water_below)
        if changed:
            self.store.save(self.state)

    async def _send(self, plant: PlantConfig, moisture: float, below: int) -> None:
        if self.notify is None:
            return
        try:
            await self.notify(
                KIND,
                {
                    "title": f"{plant.name} gießen",
                    "body": f"Erde {moisture:.0f} % (Meldung unter {below} %)",
                    "tag": f"{KIND}-{plant.id}",
                    "url": "/pflanzen/",
                },
            )
        except Exception as e:  # noqa: BLE001 – die Meldung darf die Prüfung nicht beenden
            log.warning("Gieß-Meldung für %s nicht verschickt: %s", plant.name, e)
