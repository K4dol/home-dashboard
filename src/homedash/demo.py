"""Demo mode (DEMO=true): a stand-in for Home Assistant with made-up values for exactly the
entities of the configuration. For trying the dashboard without a Home Assistant, for
screenshots and for development. Values follow the time of day (sun, consumption, prices), so
pages, history and statistics look plausible; switching works and changes the state."""

from __future__ import annotations

import asyncio
import math
import random
import time
from collections.abc import AsyncIterator, Callable
from datetime import datetime, timedelta
from typing import Any

from homedash.config import DashboardConfig
from homedash.ha import HAError, HomeAssistant
from homedash.modules import BY_KEY
from homedash.policy import Policy

TICK_S = 5
HOUR = 3600.0


def _local_hour(t: float) -> float:
    d = datetime.fromtimestamp(t)
    return d.hour + d.minute / 60 + d.second / 3600


def sun(t: float) -> float:
    """0 at night, up to 1 at noon (daylight 6:30–19:30)."""
    h = _local_hour(t)
    if h < 6.5 or h > 19.5:
        return 0.0
    return max(0.0, math.sin(math.pi * (h - 6.5) / 13)) ** 1.5


def wobble(t: float, seed: int, period: float = 1800.0) -> float:
    """Smooth noise between -1 and 1, the same for the same time (history matches the live value)."""
    return 0.6 * math.sin(t / period + seed) + 0.4 * math.sin(t / (period / 3.7) + seed * 1.7)


def _day_fraction_sun(t: float) -> float:
    """Share of the day's sunshine that has passed by time t (0…1)."""
    h = _local_hour(t)
    if h <= 6.5:
        return 0.0
    if h >= 19.5:
        return 1.0
    steps = 40
    total = sum(max(0.0, math.sin(math.pi * (k + 0.5) / steps)) ** 1.5 for k in range(steps))
    done = sum(
        max(0.0, math.sin(math.pi * (k + 0.5) / steps)) ** 1.5
        for k in range(int(steps * (h - 6.5) / 13))
    )
    return done / total


def _days(t: float) -> float:
    return t / 86400.0


# ---- value generators ---------------------------------------------------------------------
# Each spec: function of time → state, plus attributes (unit, device class)

Spec = tuple[Callable[[float], Any], dict]


def _num(f: Callable[[float], float], unit: str = "", dc: str | None = None, d: int = 1) -> Spec:
    attrs: dict[str, Any] = {"unit_of_measurement": unit} if unit else {}
    if dc:
        attrs["device_class"] = dc
    if unit in ("W", "kWh", "°C", "%"):
        attrs["state_class"] = "total_increasing" if unit == "kWh" else "measurement"
    return (lambda t: round(f(t), d)), attrs


def _counter(per_day: Callable[[float], float], base: float = 1000.0, solar: bool = False) -> Spec:
    """Energy meter: grows by about per_day each day (some days more, some less)."""

    def f(t: float) -> float:
        whole = math.floor(_days(t))
        today = _day_fraction_sun(t) if solar else (_days(t) - whole)
        k = per_day(t)
        n = whole - 20000
        return base + k * (n + today) + 0.35 * k * math.sin(n * 1.7) * (1 if n else 0)

    return _num(f, "kWh", "energy", 2)


def pv_power(t: float) -> float:
    return max(0.0, 6200 * sun(t) * (0.85 + 0.15 * wobble(t, 3, 600)))


def heat_pump_power(t: float) -> float:
    return max(0.0, 1150 - 40 * outdoor(t) + 80 * wobble(t, 18))


def home_power(t: float) -> float:
    """House without the car: base load, cooking peaks, heat pump and the metered plugs."""
    h = _local_hour(t)
    base = 380 + 250 * math.exp(-((h - 7.5) ** 2) / 2) + 700 * math.exp(-((h - 19) ** 2) / 4)
    return base + 120 * wobble(t, 5, 300) + 320 + heat_pump_power(t)


def battery_soc(t: float) -> float:
    h = _local_hour(t)
    return max(12.0, min(100.0, 35 + 60 * _day_fraction_sun(t) - 3 * max(0.0, h - 19.5)))


def battery_power(t: float) -> float:
    surplus = pv_power(t) - home_power(t)
    soc = battery_soc(t)
    if surplus > 0 and soc < 99:
        return -min(surplus, 3500)
    if surplus < 0 and soc > 13:
        return min(-surplus, 3500)
    return 0.0


def grid_power(t: float) -> float:
    return home_power(t) - pv_power(t) - battery_power(t)


def price(t: float) -> float:
    h = _local_hour(t)
    return max(
        0.01,
        0.11
        + 0.06 * math.exp(-((h - 8) ** 2) / 3)
        + 0.09 * math.exp(-((h - 19) ** 2) / 4)
        - 0.06 * sun(t)
        + 0.01 * wobble(t, 9, 5000),
    )


def outdoor(t: float) -> float:
    return 9 + 6 * math.sin(math.pi * (_local_hour(t) - 9) / 12) + wobble(t, 11, 7200)


ROLE_SPECS: dict[str, Spec] = {
    # energy
    "energy.pv_power": _num(pv_power, "W", "power", 0),
    "energy.home_power": _num(home_power, "W", "power", 0),
    "energy.grid_power": _num(grid_power, "W", "power", 0),
    "energy.battery_power": _num(battery_power, "W", "power", 0),
    "energy.battery_soc": _num(battery_soc, "%", "battery", 0),
    "energy.battery_capacity": _num(lambda t: 10.0, "kWh", None, 1),
    "energy.battery_voltage": _num(lambda t: 52.4 + 0.3 * wobble(t, 2), "V", "voltage"),
    # Daily balance: PV (about 54 kWh) + import + battery out − export − battery in ≈ house,
    # heat pump and car together, so the energy pages add up
    "energy.grid_import_energy": _counter(lambda t: 7.0),
    "energy.grid_export_energy": _counter(lambda t: 14.0, solar=True),
    "energy.battery_charge_energy": _counter(lambda t: 9.0, solar=True),
    "energy.battery_discharge_energy": _counter(lambda t: 8.5),
    "energy.price": _num(price, "€/kWh", None, 4),
    "energy.price_market": _num(lambda t: price(t) - 0.04, "€/kWh", None, 4),
    # weather
    "weather.temperature": _num(outdoor, "°C", "temperature"),
    "weather.temperature_backup": _num(lambda t: outdoor(t) + 0.4, "°C", "temperature"),
    "weather.feels_like": _num(lambda t: outdoor(t) - 1.5, "°C", "temperature"),
    "weather.humidity": _num(lambda t: 68 - 15 * sun(t) + 3 * wobble(t, 4), "%", "humidity", 0),
    "weather.dewpoint": _num(lambda t: outdoor(t) - 6, "°C", "temperature"),
    "weather.pressure": _num(lambda t: 1016 + 2 * wobble(t, 6, 20000), "hPa", "pressure"),
    "weather.wind_speed": _num(lambda t: max(0, 9 + 6 * wobble(t, 7, 900)), "km/h", "wind_speed"),
    "weather.wind_gust": _num(lambda t: max(0, 17 + 9 * wobble(t, 8, 700)), "km/h", "wind_speed"),
    "weather.wind_gust_max": _num(lambda t: 34.0, "km/h", "wind_speed"),
    "weather.wind_direction": _num(lambda t: (250 + 40 * wobble(t, 12, 1200)) % 360, "°", None, 0),
    "weather.wind_direction_avg": _num(lambda t: 250.0, "°", None, 0),
    "weather.uv_index": _num(lambda t: 5 * sun(t), "UV index", None, 1),
    "weather.solar_radiation": _num(lambda t: 720 * sun(t), "W/m²", "irradiance", 0),
    "weather.illuminance": _num(lambda t: 90000 * sun(t) + 5, "lx", "illuminance", 0),
    "weather.rain_rate": _num(lambda t: 0.0, "mm/h", "precipitation_intensity"),
    "weather.rain_day": _num(lambda t: 0.0, "mm", "precipitation"),
    "weather.indoor_temperature": _num(lambda t: 21.8 + 0.4 * wobble(t, 13), "°C", "temperature"),
    "weather.indoor_humidity": _num(lambda t: 47 + 2 * wobble(t, 14), "%", "humidity", 0),
    # heating
    "heating.outdoor_temperature": _num(outdoor, "°C", "temperature"),
    "heating.hot_water": _num(lambda t: 48 + 2 * wobble(t, 15, 4000), "°C", "temperature"),
    "heating.supply": _num(lambda t: 34 - 0.5 * outdoor(t) + wobble(t, 16), "°C", "temperature"),
    "heating.return": _num(lambda t: 29 - 0.4 * outdoor(t) + wobble(t, 17), "°C", "temperature"),
    "heating.power": _num(heat_pump_power, "W", "power", 0),
    "heating.compressor_frequency": _num(lambda t: 48 + 10 * wobble(t, 19), "Hz", "frequency", 0),
    "heating.energy_used": _counter(lambda t: 12.0),
    "heating.energy_produced": _counter(lambda t: 48.0),
    # On for 50 minutes, then 30 off: gives the cycle statistics something to count
    "heating.compressor": (
        (lambda t: "on" if (t / 60) % 80 < 50 else "off"),
        {"device_class": "running"},
    ),
    "heating.cop": _num(lambda t: 4.1 + 0.3 * wobble(t, 20), "", None, 2),
    # car
    "car.soc": _num(lambda t: min(80, 52 + 0.5 * (_local_hour(t) % 24)), "%", "battery", 0),
    "car.range": _num(
        lambda t: 3.9 * min(80, 52 + 0.5 * (_local_hour(t) % 24)), "km", "distance", 0
    ),
    "car.charge_power": _num(lambda t: 3.7 if 10 <= _local_hour(t) < 14 else 0.0, "kW", "power", 1),
    "car.energy": _counter(lambda t: 14.8, solar=True),
    "car.charging": ((lambda t: "on" if 10 <= _local_hour(t) < 14 else "off"), {}),
    "car.limit": _num(lambda t: 80.0, "%", None, 0),
    # waste
    "waste.days": _num(lambda t: 1.0, "", None, 0),
    # pets: cat flap off = outside
    "pets.presence": (
        (lambda t: "off" if pet_away(t, "cat") else "on"),
        {"device_class": "presence"},
    ),
}

# Pets: made-up outings, the same for the same day (statistics and live state agree)
PET_HOME = (51.0, 10.0)  # somewhere in a field, not a real address


def pet_outings(day: int, kind: str) -> list[tuple[float, float, bool]]:
    """(start, end, by car) of one local day (days since the epoch) for "dog" or "cat"."""
    rng = random.Random(day * 31 + (1 if kind == "dog" else 2))
    d0 = datetime.fromtimestamp(day * 86400 + 43200).replace(hour=0, minute=0, second=0).timestamp()
    out = []
    if kind == "dog":
        for hour, minutes in ((7.2, 30), (12.5, 20), (18.0, 50)):
            start = d0 + (hour + rng.uniform(-0.4, 0.4)) * HOUR
            out.append((start, start + rng.uniform(0.7, 1.3) * minutes * 60, False))
        if datetime.fromtimestamp(d0).weekday() == 6:
            start = d0 + 14 * HOUR
            out.insert(2, (start, start + rng.uniform(2, 3) * HOUR, True))
    else:
        t = d0 + rng.uniform(0, 2) * HOUR
        while t < d0 + 22 * HOUR:
            length = rng.uniform(0.2, 2.5) * HOUR
            out.append((t, t + length, False))
            t += length + rng.uniform(1, 5) * HOUR
    return out


def pet_away(t: float, kind: str) -> bool:
    day = int(datetime.fromtimestamp(t).replace(hour=12).timestamp() // 86400)
    return any(s <= t < e for d in (day - 1, day) for s, e, _ in pet_outings(d, kind))


def pet_position(t: float, start: float, end: float, car: bool) -> tuple[float, float]:
    """Round trip from home on a circle: a few km on foot, further by car."""
    f = (t - start) / max(1.0, end - start)
    r = (0.12 if car else 0.005) * math.sin(math.pi * f)
    a = 2 * math.pi * f
    return round(PET_HOME[0] + r * math.sin(a), 6), round(
        PET_HOME[1] + 1.5 * r * (1 - math.cos(a)), 6
    )


DEVICE_CLASS_SPECS: dict[str, Spec] = {
    "temperature": _num(lambda t: 21.5 + 0.5 * wobble(t, 21), "°C", "temperature"),
    "humidity": _num(lambda t: 48 + 3 * wobble(t, 22), "%", "humidity", 0),
    "power": _num(lambda t: 140 + 60 * wobble(t, 23), "W", "power", 0),
    "energy": _counter(lambda t: 1.5),
    "battery": _num(lambda t: 86.0, "%", "battery", 0),
}


def _energy_item(role: str, field: str, n: int, count: int) -> Spec | None:
    """PV strings share the PV power; single consumers each get their own level."""
    if role == "pv_strings":
        if field == "power":
            return _num(lambda t: pv_power(t) / count, "W", "power", 0)
        if field == "energy":
            return _counter(lambda t: 54.0 / count, solar=True)
    if role == "consumers":
        if field == "power":
            return _num(lambda t: 60 + 90 * n + 40 * wobble(t, 30 + n), "W", "power", 0)
        if field == "energy":
            return _counter(lambda t: 1.4 + 2.1 * n)
    return None


def _guess_sensor(eid: str) -> Spec:
    """Spec for a sensor without a known role, from words in its id."""
    name = eid.split(".", 1)[1]
    for word, dc in (
        ("temperature", "temperature"),
        ("humidity", "humidity"),
        ("power", "power"),
        ("energy", "energy"),
        ("battery", "battery"),
    ):
        if word in name:
            return DEVICE_CLASS_SPECS[dc]
    if "remaining" in name:
        return _num(lambda t: 42.0, "min", None, 0)
    if name.endswith("_state"):
        return (lambda t: "running"), {}
    return (lambda t: "ok"), {}


def _pretty(eid: str) -> str:
    words = eid.split(".", 1)[1].removeprefix("your_").replace("_", " ")
    return words[:1].upper() + words[1:]


CAMERA_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720">
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="#8fb3c9"/><stop offset="0.62" stop-color="#c9d6cf"/>
<stop offset="0.62" stop-color="#6f8a5c"/><stop offset="1" stop-color="#4d6440"/></linearGradient></defs>
<rect width="1280" height="720" fill="url(#g)"/>
<rect x="760" y="250" width="330" height="200" fill="#b9442c"/><polygon points="740,250 925,140 1110,250" fill="#3a3833"/>
<rect x="890" y="340" width="60" height="110" fill="#3a3833"/>
<text x="40" y="680" font-family="sans-serif" font-size="34" fill="#fff">{label} · {time}</text>
</svg>"""


class DemoHA(HomeAssistant):
    """Home Assistant stand-in; the rest of the dashboard cannot tell the difference."""

    def __init__(self, policy: Policy, cfg: Callable[[], DashboardConfig]):
        super().__init__("http://demo.invalid", "", policy)
        self._cfg = cfg
        self.specs: dict[str, Spec] = {}
        self.fixed: dict[str, dict] = {}
        self.version = "demo"
        self._rng = random.Random(7)
        self._names: dict[str, str] = {}
        # Pet entities (tracker or cat flap) → "dog" / "cat"
        self.pets: dict[str, str] = {}

    # ---- entities of the configuration ------------------------------------------------------

    def _build(self) -> None:
        cfg = self._cfg()
        specs: dict[str, Spec] = {}
        fixed: dict[str, dict] = {}
        names: dict[str, str] = {}
        pets: dict[str, str] = {}

        def add(eid: str, role: str | None = None, name: str | None = None) -> None:
            if not isinstance(eid, str) or "." not in eid or "*" in eid:
                return
            if name:
                names.setdefault(eid, name)
            domain = eid.split(".", 1)[0]
            if domain == "sensor":
                specs.setdefault(eid, ROLE_SPECS.get(role or "") or _guess_sensor(eid))
            elif domain == "binary_sensor" and role in ROLE_SPECS:
                specs.setdefault(eid, ROLE_SPECS[role])
                if role == "pets.presence":
                    pets[eid] = "cat"
            elif role == "pets.tracker":
                pets[eid] = "dog"
                specs.setdefault(
                    eid,
                    (
                        lambda t: "not_home" if pet_away(t, "dog") else "home",
                        {"latitude": PET_HOME[0], "longitude": PET_HOME[1], "gps_accuracy": 5},
                    ),
                )
            elif eid not in fixed:
                fixed[eid] = self._initial(eid, role)

        for key, mod in cfg.modules.items():
            spec = BY_KEY.get(key)
            if spec is None or not mod.enabled:
                continue
            for role_key, value in mod.entities.items():
                values = value if isinstance(value, list) else [value]
                for n, v in enumerate(values):
                    if isinstance(v, dict):
                        item_name = v.get("name")
                        for field, x in v.items():
                            ids = x if isinstance(x, list) else [x]
                            for eid in ids:
                                if key == "energy" and isinstance(eid, str):
                                    item = _energy_item(role_key, field, n, len(values) * len(ids))
                                    if item:
                                        specs.setdefault(eid, item)
                                add(eid, f"{key}.{field}", item_name if field != "name" else None)
                    else:
                        add(v, f"{key}.{role_key}")
        for room in cfg.rooms:
            for kind in (*room.CONTROL, "sensors"):
                for entry in getattr(room, kind):
                    add(entry.entity, None, entry.name)
        for robot in cfg.vacuum.values():
            add(robot.entity, "vacuum", robot.name)
        for plant in cfg.plants:
            add(plant.moisture, None, plant.name)
        for ev in cfg.notify.events.values():
            add(ev.entity)
        if cfg.notify.camera:
            add(cfg.notify.camera)
        self.specs = specs
        self.pets = pets
        for eid, st in fixed.items():
            st.setdefault("attributes", {})["friendly_name"] = names.get(eid) or _pretty(eid)
            if eid in self.fixed:  # keep what was switched
                st = self.fixed[eid]
            fixed[eid] = st
        self.fixed = fixed
        self._names = names

    def _initial(self, eid: str, role: str | None) -> dict:
        domain = eid.split(".", 1)[0]
        attrs: dict[str, Any] = {}
        state = "off"
        if domain == "light":
            state = "on" if self._rng.random() < 0.4 else "off"
            attrs = {
                "brightness": 180,
                "supported_color_modes": ["brightness"],
                "color_mode": "brightness",
            }
        elif domain == "cover":
            state, attrs = "open", {"current_position": 100, "supported_features": 15}
        elif domain == "climate":
            state = "heat"
            attrs = {
                "current_temperature": 21.4,
                "temperature": 22,
                "hvac_modes": ["off", "heat", "auto"],
                "hvac_action": "idle",
                "min_temp": 7,
                "max_temp": 30,
                "target_temp_step": 0.5,
            }
        elif domain == "person" or domain == "device_tracker":
            state = "home" if self._rng.random() < 0.7 else "not_home"
        elif domain == "weather":
            state = "partlycloudy"
            attrs = {"temperature": round(outdoor(time.time()), 1), "humidity": 62}
        elif domain == "camera":
            state = "idle"
        elif domain == "select" or domain == "input_select":
            options = ["off", "pv", "minpv", "now"] if role == "car.mode" else ["a", "b"]
            state, attrs = options[1], {"options": options}
        elif domain in ("number", "input_number"):
            state, attrs = "80", {"min": 0, "max": 100, "step": 1, "mode": "slider"}
        elif domain == "input_datetime":
            state, attrs = "06:30:00", {"has_date": False, "has_time": True}
        elif domain == "lock":
            state = "locked"
        elif domain == "vacuum":
            state, attrs = "docked", {"battery_level": 100, "fan_speed": "standard"}
        elif domain == "binary_sensor":
            state = "on" if role in ("car.connected",) else "off"
        elif domain == "switch":
            state = "on" if role and role.startswith("appliances") else "off"
        elif domain in ("script", "scene", "button"):
            state = "unknown" if domain == "button" else "off"
        return {"entity_id": eid, "state": state, "attributes": attrs}

    def _state_at(self, eid: str, t: float) -> dict | None:
        if eid in self.specs:
            f, attrs = self.specs[eid]
            name = self._names.get(eid) or _pretty(eid)
            return {
                "entity_id": eid,
                "state": str(f(t)),
                "attributes": {**attrs, "friendly_name": name},
            }
        return self.fixed.get(eid)

    def _now_states(self) -> dict[str, dict]:
        now = time.time()
        iso = datetime.now().astimezone().isoformat()
        out = {}
        for eid in [*self.specs, *self.fixed]:
            s = dict(self._state_at(eid, now) or {})
            s.setdefault("last_changed", iso)
            s.setdefault("last_updated", iso)
            out[eid] = s
        return out

    # ---- connection -------------------------------------------------------------------------

    async def run(self) -> None:
        self._build()
        self.states = {k: v for k, v in self._now_states().items() if self.policy.entity_allowed(k)}
        self.raw = {k: v["state"] for k, v in self.states.items()}
        self._set_connected(True)
        while True:
            await asyncio.sleep(TICK_S)
            now = time.time()
            for eid in list(self.specs):
                new = self._state_at(eid, now)
                old = self.states.get(eid)
                if new and old and new["state"] != old["state"]:
                    self._update(eid, new)

    def _update(self, eid: str, new: dict) -> None:
        iso = datetime.now().astimezone().isoformat()
        s = {**new, "last_changed": iso, "last_updated": iso}
        if eid in self.fixed:
            self.fixed[eid] = s
        self.raw[eid] = s["state"]
        if self.policy.entity_allowed(eid):
            self.states[eid] = s
            self._publish({"type": "state", "entity_id": eid, "state": s})

    async def refilter(self) -> None:
        self._build()
        self.states = {k: v for k, v in self._now_states().items() if self.policy.entity_allowed(k)}
        self.raw = {k: v["state"] for k, v in self.states.items()}
        self._publish(self.snapshot())

    async def all_entities(self) -> list[dict]:
        self._build()
        return sorted(
            (
                {
                    "id": eid,
                    "name": s["attributes"].get("friendly_name", ""),
                    "state": s["state"],
                    "unit": s["attributes"].get("unit_of_measurement", ""),
                    "class": s["attributes"].get("device_class", ""),
                }
                for eid, s in self._now_states().items()
            ),
            key=lambda x: x["id"],
        )

    # ---- actions ----------------------------------------------------------------------------

    async def run_service(
        self, domain: str, service: str, entity_ids: list[str], data: dict | None = None
    ) -> None:
        data = data or {}
        for eid in entity_ids:
            cur = self.fixed.get(eid)
            if cur is None:
                continue
            s = {**cur, "attributes": dict(cur.get("attributes", {}))}
            a = s["attributes"]
            if service in ("turn_on", "turn_off", "toggle", "lock", "unlock"):
                on = {"turn_on": True, "turn_off": False, "toggle": s["state"] != "on"}.get(service)
                if service in ("lock", "unlock"):
                    s["state"] = "locked" if service == "lock" else "unlocked"
                elif domain == "climate":
                    s["state"] = "heat" if on else "off"
                else:
                    s["state"] = "on" if on else "off"
                if "brightness" in data:
                    a["brightness"] = data["brightness"]
                if "brightness_pct" in data:
                    a["brightness"] = round(data["brightness_pct"] * 2.55)
            elif service in ("open_cover", "close_cover"):
                s["state"] = "open" if service == "open_cover" else "closed"
                a["current_position"] = 100 if service == "open_cover" else 0
            elif service == "set_cover_position":
                a["current_position"] = data.get("position", 0)
                s["state"] = "open" if a["current_position"] else "closed"
            elif service == "set_temperature":
                a["temperature"] = data.get("temperature", a.get("temperature"))
            elif service == "set_hvac_mode":
                s["state"] = data.get("hvac_mode", s["state"])
            elif service == "select_option":
                s["state"] = data.get("option", s["state"])
            elif service == "set_value":
                s["state"] = str(data.get("value", s["state"]))
            elif service == "set_datetime":
                s["state"] = data.get("time", s["state"])
            elif domain == "vacuum":
                s["state"] = {"start": "cleaning", "return_to_base": "returning"}.get(
                    service, "idle"
                )
            self._update(eid, s)
        if domain in ("script", "scene"):
            # "all off" scripts: switch the demo lights off
            for eid, st in list(self.fixed.items()):
                if eid.startswith("light.") and st["state"] == "on" and "off" in entity_ids[0]:
                    self._update(eid, {**st, "state": "off"})

    async def registry(self) -> tuple[list[dict], list[dict]]:
        return [], []

    async def forecast(self, entity_id: str, kind: str) -> list[dict]:
        now = datetime.now().astimezone().replace(minute=0, second=0, microsecond=0)
        if kind == "hourly":
            out = []
            for k in range(24):
                t = now + timedelta(hours=k)
                ts = t.timestamp()
                out.append(
                    {
                        "datetime": t.isoformat(),
                        "condition": "sunny"
                        if sun(ts) > 0.5
                        else "partlycloudy"
                        if sun(ts)
                        else "clear-night",
                        "temperature": round(outdoor(ts), 1),
                        "precipitation": 0,
                        "precipitation_probability": 10,
                        "wind_speed": 12,
                    }
                )
            return out
        conditions = ["sunny", "partlycloudy", "cloudy", "rainy", "partlycloudy", "sunny", "sunny"]
        return [
            {
                "datetime": (now + timedelta(days=k)).isoformat(),
                "condition": conditions[k % 7],
                "temperature": 14 + (k % 3),
                "templow": 5 + (k % 2),
                "precipitation": 2.5 if conditions[k % 7] == "rainy" else 0,
                "precipitation_probability": 70 if conditions[k % 7] == "rainy" else 10,
            }
            for k in range(7)
        ]

    async def statistics(
        self, entity_ids: list[str], start: datetime, end: datetime, period: str, types: list[str]
    ) -> dict:
        step = {"5minute": 300, "hour": 3600, "day": 86400, "week": 7 * 86400, "month": 30 * 86400}[
            period
        ]
        t0 = start.timestamp()
        t0 -= t0 % step if step < 86400 else 0
        if step >= 86400:
            d = datetime.fromtimestamp(t0).replace(hour=0, minute=0, second=0, microsecond=0)
            t0 = d.timestamp()
        t_end = min(end.timestamp(), time.time())
        out: dict[str, list] = {}
        for eid in entity_ids:
            if eid not in self.specs:
                continue
            f, _ = self.specs[eid]
            if not isinstance(f(t0), int | float):
                continue  # on/off states have no statistics
            rows = []
            t = t0
            while t < t_end:
                samples = [float(f(t + k * step / 12)) for k in range(12)]
                row: dict[str, Any] = {"start": int(t * 1000), "end": int((t + step) * 1000)}
                first, last = float(f(t)), float(f(min(t + step, t_end)))
                for kind in types:
                    if kind == "mean":
                        row["mean"] = sum(samples) / len(samples)
                    elif kind == "min":
                        row["min"] = min(samples)
                    elif kind == "max":
                        row["max"] = max(samples)
                    elif kind == "change":
                        row["change"] = max(0.0, last - first)
                    elif kind in ("sum", "state"):
                        row[kind] = last
                rows.append(row)
                t += step
            out[eid] = rows
        return out

    def _pet_history(self, eid: str, t0: float, t1: float, attributes: bool) -> list[dict]:
        kind = self.pets[eid]
        f, attrs = self.specs[eid]

        def row(t: float, pos: tuple[float, float] = PET_HOME) -> dict:
            r = {"s": str(f(t)), "t": datetime.fromtimestamp(t).astimezone().isoformat()}
            if attributes:
                r["a"] = {**attrs, "latitude": pos[0], "longitude": pos[1]}
            return r

        rows = [row(t0)]
        day = int(t0 // 86400) - 1
        while day * 86400 < t1 + 86400:
            for s, e, car in pet_outings(day, kind):
                for t in (s, e):
                    if t0 < t <= t1:
                        rows.append(row(t + (1 if t == e else 0)))
                if attributes:
                    t = s + 600
                    while t < e:
                        if t0 < t <= t1:
                            rows.append(row(t, pet_position(t, s, e, car)))
                        t += 600
            day += 1
        return sorted(rows, key=lambda r: datetime.fromisoformat(r["t"]))

    async def history(
        self, entity_ids: list[str], start: datetime, end: datetime, attributes: bool = False
    ) -> dict:
        t0, t1 = start.timestamp(), min(end.timestamp(), time.time())
        step = max(300.0, (t1 - t0) / 288)
        out: dict[str, list] = {}
        for eid in entity_ids:
            if eid in self.pets and eid in self.specs:
                out[eid] = self._pet_history(eid, t0, t1, attributes)
            elif eid in self.specs:
                f, _ = self.specs[eid]
                pts = []
                t = t0
                while t <= t1:
                    pts.append(
                        {"s": str(f(t)), "t": datetime.fromtimestamp(t).astimezone().isoformat()}
                    )
                    t += step
                out[eid] = pts
            elif eid in self.fixed:
                out[eid] = [
                    {
                        "s": self.fixed[eid]["state"],
                        "t": datetime.fromtimestamp(t0).astimezone().isoformat(),
                    }
                ]
        return out

    async def logbook(self, entity_id: str, start: datetime, end: datetime) -> list[dict]:
        return []

    async def camera_snapshot(self, entity_id: str) -> tuple[bytes, str]:
        label = self._names.get(entity_id) or _pretty(entity_id)
        svg = CAMERA_SVG.replace("{label}", label).replace(
            "{time}", datetime.now().strftime("%H:%M:%S")
        )
        return svg.encode(), "image/svg+xml"

    async def camera_stream(self, entity_id: str) -> tuple[AsyncIterator[bytes], str, Any]:
        raise HAError("Kamera-Stream nicht verfügbar (Demo).")

    async def close(self) -> None:
        await self._http.aclose()
