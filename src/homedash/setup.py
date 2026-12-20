"""Setup: checks the configuration, derives what the browser may see and switch, and serves the
setup editor (admins only).

Configuration on disk: one YAML file (``CONFIG_FILE``, default ``<DATA_DIR>/dashboard.yaml``).
The editor rewrites the whole file and keeps the previous one as ``dashboard.yaml.bak``.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from homedash.modules import BY_KEY, MODULES, PAGE_MODULES, derived_patterns, walk

if TYPE_CHECKING:
    from homedash.config import DashboardConfig, EnvSettings

log = logging.getLogger(__name__)

ENTITY_RE = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
# Modules that are on by themselves when their own section is filled in
SECTION_MODULES = {"rooms": "rooms", "vacuum": "vacuum", "plants": "plants", "mesh": "mesh"}


def check_config(cfg: DashboardConfig) -> list[str]:
    """Problems of a configuration as sentences (empty = fine)."""
    problems: list[str] = []
    for key, mod in cfg.modules.items():
        spec = BY_KEY.get(key)
        if spec is None:
            problems.append(f"Unbekanntes Modul „{key}“")
            continue
        for role_key, value in mod.entities.items():
            role = spec.roles_by_key.get(role_key)
            if role is None:
                problems.append(f"{key}: unbekannte Rolle „{role_key}“")
                continue
            if role.kind == "items":
                if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
                    problems.append(f"{key}.{role_key}: erwartet eine Liste von Einträgen")
            elif role.kind == "many":
                if isinstance(value, str):
                    mod.entities[role_key] = [value]
                elif not isinstance(value, list | type(None)):
                    problems.append(f"{key}.{role_key}: erwartet eine Liste von Entitäten")
            elif not isinstance(value, str | type(None)):
                problems.append(f"{key}.{role_key}: erwartet eine Entität")
        for r, eid in walk(spec, mod.entities):
            if not ENTITY_RE.match(eid):
                problems.append(f"{key}: „{eid}“ ist keine Entität")
            elif r.domains and eid.split(".", 1)[0] not in r.domains:
                problems.append(
                    f"{key}: {eid} passt nicht zu „{r.de}“ (erwartet: {', '.join(r.domains)})"
                )
        known = {o.key for o in spec.options}
        for opt in mod.options:
            if opt not in known:
                problems.append(f"{key}: unbekannte Einstellung „{opt}“")
    ids = [r.id for r in cfg.rooms]
    if len(ids) != len(set(ids)):
        problems.append("Zwei Räume haben dieselbe id")
    return problems


def enabled(cfg: DashboardConfig, key: str, e: EnvSettings | None = None) -> bool:
    """Is the module on? Listed modules follow their switch; a few turn on by themselves when
    their section (rooms, vacuum …) or their .env settings are filled in."""
    if key in cfg.modules:
        return cfg.modules[key].enabled
    if key in SECTION_MODULES:
        return bool(getattr(cfg, SECTION_MODULES[key]))
    if e is not None and key == "server":
        return bool(e.proxmox_url or e.docker_hosts)
    if e is not None and key == "network":
        return bool(e.opnsense_url or e.unifi_url or e.pihole_url or e.speedtest_url)
    return False


def access(cfg: DashboardConfig) -> tuple[set[str], set[str]]:
    """(visible, switchable) entity ids and glob patterns of the configuration."""
    visible: set[str] = set()
    control: set[str] = set()
    for spec in MODULES:
        mod = cfg.modules.get(spec.key)
        if mod is None or not mod.enabled:
            continue
        for role, eid in walk(spec, mod.entities):
            (control if role.control else visible).add(eid)
            visible.update(derived_patterns(role, eid))
    # Reolink cameras: everything of the device (pan/tilt, zoom, night vision, siren …)
    for key in ("camera", "babycam"):
        mod = cfg.modules.get(key)
        device = (mod.options.get("device") or "") if mod and mod.enabled else ""
        if re.fullmatch(r"[a-z0-9_]+", device):
            visible.update(f"{d}.{device}_*" for d in ("binary_sensor", "sensor", "camera"))
            control.update(
                f"{d}.{device}_*"
                for d in ("button", "number", "select", "switch", "siren", "light")
            )
    if enabled(cfg, "rooms"):
        for room in cfg.rooms:
            for eid, switchable in room.entities():
                (control if switchable else visible).add(eid)
    if enabled(cfg, "vacuum"):
        for vac in cfg.vacuum.values():
            obj = vac.entity.split(".", 1)[1]
            control.add(vac.entity)
            visible.update(
                f"{d}.{obj}_*" for d in ("sensor", "binary_sensor", "select", "switch", "number")
            )
            visible.add(vac.map or f"camera.{obj}_map")
            visible.update(vac.settings)
            for opts in vac.options.values():
                for choice in opts.values():
                    visible.update(choice)
    if enabled(cfg, "plants"):
        for plant in cfg.plants:
            visible.add(plant.moisture)
            if plant.battery:
                visible.add(plant.battery)
    visible.update(notify_entities(cfg))
    visible.update(cfg.extra.entities)
    control.update(cfg.extra.controls)
    return visible - control, control


# {sensor.x} or {sensor.x|table} in the texts of a notification
_PLACEHOLDER = re.compile(r"\{([a-z_]+\.[a-z0-9_]+)(?:\|[a-z_]+)?\}")


def notify_entities(cfg: DashboardConfig) -> set[str]:
    """Everything the notifications read: Home Assistant only reports allowed entities."""
    n = cfg.notify
    out = {n.camera} if n.camera else set()
    for ev in n.events.values():
        out.add(ev.entity)
        texts = [ev.title, ev.body]
        if ev.when:
            out.add(ev.when)
        if isinstance(ev.camera, str):
            out.add(ev.camera)
        if ev.nearer:
            out.add(ev.nearer.entity)
        if ev.clear:
            texts += [ev.clear.title, ev.clear.body]
        for text in texts:
            out.update(_PLACEHOLDER.findall(text))
    return out


def pages(cfg: DashboardConfig, e: EnvSettings | None = None) -> list[str]:
    """Pages with at least one module switched on (overview and settings always exist)."""
    return [p for p, mods in PAGE_MODULES.items() if any(enabled(cfg, m, e) for m in mods)]


def client_config(cfg: DashboardConfig, e: EnvSettings | None = None) -> dict:
    """What the browser needs to build its pages: modules that are on, with their entities."""
    mods = {}
    for spec in MODULES:
        if not enabled(cfg, spec.key, e):
            continue
        mod = cfg.modules.get(spec.key)
        options = {o.key: o.default for o in spec.options}
        if mod is not None:
            options.update(mod.options)
        mods[spec.key] = {"entities": mod.entities if mod else {}, "options": options}
    return {
        "general": cfg.general.model_dump(),
        "modules": mods,
        "pages": pages(cfg, e),
        "rooms": [r.model_dump(exclude_defaults=True) for r in cfg.rooms]
        if enabled(cfg, "rooms")
        else [],
        "vacuum": [
            {"key": k, **v.model_dump(exclude={"settings", "options"})}
            | {"options": {g: list(c) for g, c in v.options.items()}}
            for k, v in cfg.vacuum.items()
        ]
        if enabled(cfg, "vacuum")
        else [],
        "live": cfg.live.model_dump(),
        # Extras configured in .env (only whether, never the address)
        "services": {"teslamate": bool(e and e.teslamate_db_url.get_secret_value())},
    }


# ---- Reading and writing the file -----------------------------------------------------------


def to_yaml(data: dict) -> str:
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=100)


def save(path: Path, data: dict) -> None:
    """Write atomically; the previous file stays as .bak."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(to_yaml(data), encoding="utf-8")
    if path.exists():
        os.replace(path, path.with_suffix(path.suffix + ".bak"))
    os.replace(tmp, path)


def raw(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
