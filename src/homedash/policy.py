"""Access rules: which entities the browser sees and which it may switch.

Both lists are derived from the configuration (homedash.setup.access): every entity a module or
room names is visible, entities of roles marked ``control`` may be switched with the services of
their domain (homedash.modules.DOMAIN_SERVICES). Everything else is invisible to the browser.
"""

from __future__ import annotations

from fnmatch import fnmatchcase

from homedash.modules import DOMAIN_SERVICES

# Targets only by entity_id; anything else would bypass the entity rules
TARGET_KEYS = {"entity_id", "device_id", "area_id", "floor_id", "label_id", "target"}
MAX_DATA_KEYS = 10


class PolicyError(ValueError):
    """Refused; the message is a sentence for the user."""


class _Matcher:
    """Exact ids in a set, glob patterns in a list."""

    def __init__(self, patterns: list[str] | set[str]):
        self.exact = {p for p in patterns if not any(c in p for c in "*?[")}
        self.globs = [p for p in patterns if p not in self.exact]

    def __call__(self, entity_id: str) -> bool:
        return entity_id in self.exact or any(fnmatchcase(entity_id, p) for p in self.globs)


class Policy:
    def __init__(self, visible: list[str] | set[str], controls: list[str] | set[str] = ()):
        self.update(visible, controls)

    def update(self, visible: list[str] | set[str], controls: list[str] | set[str]) -> None:
        self._visible = _Matcher(set(visible) | set(controls))
        self._control = _Matcher(set(controls))

    def entity_allowed(self, entity_id: str) -> bool:
        return self._visible(entity_id)

    def may_control(self, entity_id: str) -> bool:
        return self._control(entity_id)

    def check_call(
        self, domain: str, service: str, entity_ids: list[str], data: dict | None
    ) -> None:
        if service not in DOMAIN_SERVICES.get(domain, ()):
            raise PolicyError(f"Aktion {domain}.{service} ist nicht freigegeben.")
        if not entity_ids:
            raise PolicyError("Keine Entität angegeben.")
        for eid in entity_ids:
            if eid.split(".", 1)[0] != domain:
                raise PolicyError(f"{eid} passt nicht zur Aktion {domain}.{service}.")
            if not self.entity_allowed(eid):
                raise PolicyError(f"{eid} ist nicht freigegeben.")
            if not self.may_control(eid):
                raise PolicyError(f"{eid} ist nur zur Anzeige freigegeben.")
        data = data or {}
        if TARGET_KEYS & data.keys():
            raise PolicyError("Ziele nur über entity_id angeben.")
        if len(data) > MAX_DATA_KEYS:
            raise PolicyError("Zu viele Parameter.")
