"""Staubsauger: ganze Wohnung oder einzelne Räume putzen, vorher die feste Einstellung setzen.

Der Browser wählt nur Räume (Segment-Nummern des Saugers) und je Gruppe eine Wahl aus
config/dashboard.yaml (`vacuum.options`); welche Entität welchen Wert bekommt, steht allein dort.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from homedash.config import Setting, VacuumConfig
from homedash.ha import HomeAssistant

log = logging.getLogger("homedash.vacuum")

# In diesen Zuständen läuft schon eine Reinigung; ein neuer Auftrag würde sie ersetzen
BUSY = {"cleaning", "returning"}
# Verliert die Dreame-Integration den Sauger, bleibt der letzte Zustand stehen (nicht
# „unavailable“). Ein echter Lauf meldet sich viel öfter; so lange ohne Änderung = eingefroren.
STALE_S = 3 * 3600
# Nach dem Start bereitet er sich erst in der Station vor (Mopp, Wasser) und meldet so lange
# „docked“ mit `started`; danach fährt er los
PREPARE_S = 10 * 60


def _age_s(iso: str | None, now: datetime) -> float | None:
    try:
        return (now - datetime.fromisoformat(iso)).total_seconds() if iso else None
    except (TypeError, ValueError):
        return None


def activity(state: dict | None, now: datetime | None = None) -> str | None:
    """Was der Sauger gerade tut, für „Läuft gerade“, Punkt und Startsperre:
    cleaning, returning, paused, error, preparing (Auftrag angenommen, noch in der Station),
    stale (letzter Stand „unterwegs“, aber seit STALE_S keine Meldung) oder None (in Ruhe).
    Gleich halten mit activity() in web/src/lib/vacuum.js."""
    if not state:
        return None
    now = now or datetime.now(UTC)
    value = state.get("state")
    if value in BUSY:
        age = _age_s(state.get("last_updated"), now)
        return "stale" if age is not None and age > STALE_S else value
    if value in ("paused", "error"):
        return value
    if value == "docked" and (state.get("attributes") or {}).get("started"):
        age = _age_s(state.get("last_changed"), now)
        if age is not None and age < PREPARE_S:
            return "preparing"
    return None


class VacuumError(ValueError):
    """Abgelehnt; die Nachricht ist ein Satz für die Anzeige."""


def _value(setting: Setting) -> str:
    """Wert so, wie HA ihn als Zustand zeigt (YAML macht aus on/off ein bool)."""
    if isinstance(setting, bool):
        return "on" if setting else "off"
    return str(setting)


def _same(state: str | None, setting: Setting) -> bool:
    if state is None:
        return False
    if isinstance(setting, (int, float)) and not isinstance(setting, bool):
        try:
            return float(state) == float(setting)
        except ValueError:
            return False
    return state == _value(setting)


def rooms(attributes: dict) -> list[int]:
    """Segment-Nummern der gewählten Karte, in der Putz-Reihenfolge des Saugers."""
    by_map = attributes.get("rooms") or {}
    ids = [r["id"] for r in by_map.get(attributes.get("selected_map"), []) if "id" in r]
    order = attributes.get("cleaning_sequence") or []
    return sorted(ids, key=lambda i: order.index(i) if i in order else len(order))


class Vacuum:
    def __init__(self, ha: HomeAssistant, cfg: VacuumConfig):
        self.ha = ha
        self.cfg = cfg

    def settings(self, options: dict[str, str]) -> dict[str, Setting]:
        unknown = options.keys() - self.cfg.options.keys()
        if unknown:
            raise VacuumError(f"Unbekannte Einstellung: {', '.join(sorted(unknown))}.")
        result = dict(self.cfg.settings)
        for group, choices in self.cfg.options.items():
            choice = options.get(group, next(iter(choices)))
            if choice not in choices:
                raise VacuumError(f"Unbekannte Wahl „{choice}“ für {group}.")
            result.update(choices[choice])
        return result

    async def _apply(self, entity_id: str, setting: Setting) -> None:
        current = (self.ha.states.get(entity_id) or {}).get("state")
        if _same(current, setting):
            return
        domain = entity_id.split(".", 1)[0]
        if domain == "select":
            service, data = "select_option", {"option": _value(setting)}
        elif domain == "number":
            service, data = "set_value", {"value": setting}
        elif domain == "switch":
            service, data = ("turn_on" if _value(setting) == "on" else "turn_off"), {}
        else:
            raise VacuumError(f"{entity_id} lässt sich nicht einstellen.")
        await self.ha.run_service(domain, service, [entity_id], data)

    async def clean(self, segments: list[int] | None, options: dict[str, str]) -> list[int] | None:
        """Ohne Räume: ganze Wohnung (ohne `exclude`). Gibt die Räume in Putz-Reihenfolge zurück."""
        vac = self.ha.states.get(self.cfg.entity)
        if vac is None or vac["state"] == "unavailable":
            raise VacuumError("Der Staubsauger ist gerade nicht erreichbar.")
        doing = activity(vac)
        if doing == "stale":
            raise VacuumError(
                "Der Staubsauger meldet sich seit Stunden nicht (Dreame-Verbindung) – "
                "in der Dreame-App prüfen."
            )
        if doing == "preparing":
            raise VacuumError("Der Staubsauger startet gerade in der Station.")
        if doing in BUSY:
            raise VacuumError("Der Staubsauger ist schon unterwegs – erst stoppen.")
        settings = self.settings(options)
        known = [i for i in rooms(vac["attributes"]) if i not in self.cfg.exclude]
        if segments is not None:
            if not segments or set(segments) - set(known):
                raise VacuumError("Diese Räume kennt der Staubsauger nicht.")
            segments = [i for i in known if i in segments]
        elif self.cfg.exclude:
            # Ganze Wohnung ohne die ausgeschlossenen Räume geht nur als Raum-Reinigung
            if not known:
                raise VacuumError("Der Staubsauger meldet gerade keine Räume.")
            segments = known

        for entity_id, setting in settings.items():
            await self._apply(entity_id, setting)
        if segments is None:
            await self.ha.run_service("vacuum", "start", [self.cfg.entity])
        else:
            await self.ha.run_service(
                "dreame_vacuum", "vacuum_clean_segment", [self.cfg.entity], {"segments": segments}
            )
        log.info("Staubsauger gestartet: %s, %s", segments or "alles", options or "Standard")
        return segments
