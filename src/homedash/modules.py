"""Module registry: every optional feature of the dashboard, the entities it needs ("roles") and
what the browser may do with them.

The configuration (``modules:`` in dashboard.yaml) maps roles to entity ids. Everything the
browser may see or switch is derived from that mapping – there is no separate allowlist to keep
in sync. A role marked ``control`` may be switched from the dashboard; every other role is
display-only.

Roles come in three shapes:

* ``one``   – a single entity id: ``pv_power: sensor.inverter_power``
* ``many``  – a list of entity ids: ``persons: [person.alice, person.bob]``
* ``items`` – a list of named entries with their own fields, e.g. PV strings
  ``[{name: East, power: sensor.east_power, energy: [sensor.east_energy]}]``

The same registry drives the setup editor (labels, help, which domains to offer) – it is served
to admins under /api/setup/schema.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Kind = Literal["one", "many", "items"]


@dataclass(frozen=True)
class Role:
    key: str
    # Entity domains the role accepts; empty = any domain
    domains: tuple[str, ...]
    en: str
    de: str
    kind: Kind = "one"
    # May be switched from the dashboard (otherwise display only)
    control: bool = False
    help_en: str = ""
    help_de: str = ""
    # Shape of an entry for kind "items" (``name`` and ``icon`` are always available)
    fields: tuple[Role, ...] = ()
    # Extra text fields of an item (key → (en, de)), e.g. ``part_of`` of a consumer
    texts: tuple[tuple[str, str, str], ...] = ()
    # Glob patterns derived from the entity id, e.g. all sensors of a vacuum
    derived: tuple[str, ...] = ()


@dataclass(frozen=True)
class Option:
    key: str
    type: Literal["str", "int", "float", "bool", "list"]
    default: Any
    en: str
    de: str
    help_en: str = ""
    help_de: str = ""


@dataclass(frozen=True)
class Module:
    key: str
    en: str
    de: str
    icon: str
    # Dashboard pages this module contributes to (frontend routes)
    pages: tuple[str, ...]
    roles: tuple[Role, ...] = ()
    options: tuple[Option, ...] = ()
    help_en: str = ""
    help_de: str = ""
    # Feature works without Home Assistant entities (configured through .env)
    env_only: bool = False
    roles_by_key: dict[str, Role] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "roles_by_key", {r.key: r for r in self.roles})


def R(key: str, domains: str, en: str, de: str, **kw: Any) -> Role:
    return Role(key, tuple(domains.split()), en, de, **kw)


def C(key: str, domains: str, en: str, de: str, **kw: Any) -> Role:
    """A role that may be switched."""
    return Role(key, tuple(domains.split()), en, de, control=True, **kw)


S = "sensor"
B = "binary_sensor"
NUM = "sensor input_number number"
SWITCH = "switch input_boolean light fan"

# Services the browser may call per domain – only on entities of roles marked ``control``.
DOMAIN_SERVICES: dict[str, frozenset[str]] = {
    "light": frozenset({"turn_on", "turn_off", "toggle"}),
    "switch": frozenset({"turn_on", "turn_off", "toggle"}),
    "input_boolean": frozenset({"turn_on", "turn_off", "toggle"}),
    "fan": frozenset({"turn_on", "turn_off", "toggle", "set_percentage"}),
    "cover": frozenset({"open_cover", "close_cover", "stop_cover", "set_cover_position"}),
    "climate": frozenset(
        {
            "set_temperature",
            "set_hvac_mode",
            "turn_on",
            "turn_off",
            "set_fan_mode",
            "set_preset_mode",
        }
    ),
    "scene": frozenset({"turn_on"}),
    "script": frozenset({"turn_on"}),
    "button": frozenset({"press"}),
    "select": frozenset({"select_option"}),
    "input_select": frozenset({"select_option"}),
    "number": frozenset({"set_value"}),
    "input_number": frozenset({"set_value"}),
    "input_datetime": frozenset({"set_datetime"}),
    "lock": frozenset({"lock", "unlock"}),
    "siren": frozenset({"turn_on", "turn_off"}),
    "vacuum": frozenset({"start", "pause", "stop", "return_to_base", "locate"}),
    "automation": frozenset({"turn_on", "turn_off"}),
    "timer": frozenset({"start", "pause", "cancel"}),
}

LIGHT_ITEMS = (C("entity", "light switch", "Light", "Licht"),)


MODULES: tuple[Module, ...] = (
    Module(
        "people",
        "People",
        "Personen",
        "account",
        ("overview",),
        roles=(R("persons", "person device_tracker", "People", "Personen", kind="many"),),
        help_en="Who is at home, shown on the overview.",
        help_de="Wer zuhause ist, auf der Übersicht.",
    ),
    Module(
        "modes",
        "Quick actions",
        "Schnellaktionen",
        "gesture-tap-button",
        ("overview",),
        roles=(
            R(
                "modes",
                "input_boolean switch scene script",
                "Modes and scenes",
                "Modi und Szenen",
                kind="items",
                fields=(C("entity", "input_boolean switch scene script", "Entity", "Entität"),),
                help_en="Tiles on the overview, e.g. an input_boolean 'Cooking' that your own "
                "automations react to.",
                help_de="Kacheln auf der Übersicht, z. B. ein input_boolean „Kochen“, auf das "
                "eigene Automationen reagieren.",
            ),
            C(
                "all_off",
                "script scene",
                "“All lights off”",
                "„Alle Lichter aus“",
                help_en="Script or scene; without it the button switches off every room light.",
                help_de="Skript oder Szene; ohne schaltet der Knopf alle Raumlichter aus.",
            ),
        ),
    ),
    Module(
        "weather",
        "Weather",
        "Wetter",
        "weather-partly-cloudy",
        ("overview", "weather"),
        roles=(
            R(
                "forecast",
                "weather",
                "Weather service",
                "Wetterdienst",
                help_en="Condition and forecast, e.g. Met.no or OpenWeatherMap.",
                help_de="Lage und Vorhersage, z. B. Met.no oder OpenWeatherMap.",
            ),
            R(
                "temperature",
                S,
                "Outdoor temperature",
                "Außentemperatur",
                help_en="Weather station; falls back to the weather service.",
                help_de="Wetterstation; sonst gilt der Wetterdienst.",
            ),
            R(
                "temperature_backup",
                S,
                "Second outdoor sensor",
                "Zweiter Außenfühler",
                help_en="Used while the station is offline, e.g. the heat pump's sensor.",
                help_de="Gilt, solange die Station ausfällt, z. B. der Fühler der Wärmepumpe.",
            ),
            R("feels_like", S, "Feels like", "Gefühlt"),
            R("humidity", S, "Humidity", "Luftfeuchte"),
            R("dewpoint", S, "Dew point", "Taupunkt"),
            R("pressure", S, "Air pressure (relative)", "Luftdruck (relativ)"),
            R("wind_speed", S, "Wind speed", "Wind"),
            R("wind_gust", S, "Wind gust", "Böen"),
            R("wind_gust_max", S, "Strongest gust today", "Stärkste Böe heute"),
            R("wind_direction", S, "Wind direction", "Windrichtung"),
            R("wind_direction_avg", S, "Wind direction (10 min)", "Windrichtung (10 min)"),
            R("uv_index", S, "UV index", "UV-Index"),
            R("solar_radiation", S, "Solar radiation", "Sonnenstrahlung"),
            R("illuminance", S, "Illuminance", "Helligkeit"),
            R("raining", B, "Raining", "Regnet"),
            R("rain_rate", S, "Rain rate", "Regenrate"),
            R("rain_event", S, "Rain (event)", "Regen (Ereignis)"),
            R("rain_hour", S, "Rain (hour)", "Regen (Stunde)"),
            R("rain_day", S, "Rain (today)", "Regen (heute)"),
            R("rain_24h", S, "Rain (24 h)", "Regen (24 h)"),
            R("rain_week", S, "Rain (week)", "Regen (Woche)"),
            R("rain_month", S, "Rain (month)", "Regen (Monat)"),
            R("rain_year", S, "Rain (year)", "Regen (Jahr)"),
            R("indoor_temperature", S, "Indoor temperature", "Innentemperatur"),
            R("indoor_humidity", S, "Indoor humidity", "Innenluftfeuchte"),
            R("lightning_distance", S, "Lightning distance", "Blitz-Entfernung"),
            R("lightning_count", S, "Lightning strikes", "Blitze"),
            R("lightning_last", S, "Last lightning strike", "Letzter Blitz"),
            R("batteries", S, "Station batteries", "Batterien der Station", kind="many"),
        ),
        options=(
            Option(
                "radar_lat",
                "float",
                0.0,
                "Rain radar: latitude of the map centre",
                "Regenradar: Breite der Kartenmitte",
                help_en="Empty or 0 = no rain radar. A rough value is enough (e.g. 48.2).",
                help_de="Leer oder 0 = kein Regenradar. Ein grober Wert reicht (z. B. 48,2).",
            ),
            Option(
                "radar_lng",
                "float",
                0.0,
                "Rain radar: longitude of the map centre",
                "Regenradar: Länge der Kartenmitte",
            ),
            Option("radar_zoom", "int", 7, "Rain radar: zoom (4–10)", "Regenradar: Zoom (4–10)"),
        ),
    ),
    Module(
        "energy",
        "Energy",
        "Energie",
        "transmission-tower",
        ("overview", "energy"),
        roles=(
            R("pv_power", S, "PV power", "PV-Leistung"),
            R("home_power", S, "Home consumption", "Hausverbrauch"),
            R(
                "grid_power",
                S,
                "Grid power",
                "Netz",
                help_en="Positive = import, negative = export.",
                help_de="Positiv = Bezug, negativ = Einspeisung.",
            ),
            R(
                "battery_power",
                S,
                "Battery power",
                "Akku-Leistung",
                help_en="Positive = discharging, negative = charging (as evcc reports it).",
                help_de="Positiv = entladen, negativ = laden (wie evcc).",
            ),
            R("battery_soc", S, "Battery level", "Akkustand"),
            R("battery_capacity", S, "Battery capacity (kWh)", "Akku-Kapazität (kWh)"),
            R("battery_min_soc", S, "Battery minimum level", "Akku-Mindeststand"),
            R("battery_state", S, "Battery state", "Akku-Zustand"),
            R("battery_voltage", S, "Battery voltage", "Akku-Spannung"),
            R(
                "grid_status",
                f"{S} {B}",
                "Grid status",
                "Netzstatus",
                help_en="Shows a power cut. A binary sensor is “off” without grid; for a sensor "
                "list the outage values below (Victron: not_connected).",
                help_de="Zeigt einen Stromausfall. Binärsensor „aus“ = kein Netz; bei einem Sensor "
                "die Werte unten eintragen (Victron: not_connected).",
            ),
            R(
                "phases",
                S,
                "Phases (L1, L2, L3)",
                "Phasen (L1, L2, L3)",
                kind="items",
                fields=(
                    R("load", S, "Consumption", "Verbrauch"),
                    R("grid", S, "Grid power", "Netzleistung"),
                    R("voltage", S, "Voltage", "Spannung"),
                ),
            ),
            R(
                "pv_strings",
                S,
                "PV strings",
                "PV-Strings",
                kind="items",
                fields=(
                    R("power", S, "Power", "Leistung", kind="many"),
                    R("energy", S, "Energy meter (total)", "Zähler (gesamt)", kind="many"),
                ),
                help_en="Several sensors per string are added up.",
                help_de="Mehrere Sensoren je String werden addiert.",
            ),
            R("grid_import_energy", S, "Grid import meter", "Zähler Bezug"),
            R("grid_export_energy", S, "Grid export meter", "Zähler Einspeisung"),
            R("battery_charge_energy", S, "Battery charge meter", "Zähler Akku geladen"),
            R("battery_discharge_energy", S, "Battery discharge meter", "Zähler Akku entladen"),
            R(
                "consumers",
                S,
                "Consumers",
                "Verbraucher",
                kind="items",
                fields=(
                    R("power", S, "Power", "Leistung"),
                    R("energy", S, "Energy meter", "Zähler"),
                ),
                texts=(("part_of", "Included in (name)", "Steckt in (Name)"),),
                help_en="Plugs and meters of single devices for the energy flow.",
                help_de="Steckdosen und Zähler einzelner Geräte für den Energiefluss.",
            ),
            R("price", S, "Electricity price (now)", "Strompreis (jetzt)"),
            R(
                "price_market",
                S,
                "Market price with forecast",
                "Börsenpreis mit Vorschau",
                help_en="EPEX Spot integration: sensor with the “data” attribute.",
                help_de="EPEX-Spot-Integration: Sensor mit dem Attribut „data“.",
            ),
            R(
                "price_level",
                S,
                "Price level (0–1)",
                "Preisniveau (0–1)",
                help_en="Quantile of today's prices, EPEX Spot “quantile”.",
                help_de="Quantil der heutigen Preise, EPEX Spot „quantile“.",
            ),
            R("price_low", S, "Lowest price today", "Tiefster Preis heute"),
            R("price_avg", S, "Average price today", "Durchschnittspreis heute"),
            R("price_high", S, "Highest price today", "Höchster Preis heute"),
            R("price_rank", S, "Price rank", "Preisrang"),
            R("prices_tomorrow", B, "Prices for tomorrow available", "Preise für morgen da"),
        ),
        options=(
            Option(
                "outage_states",
                "list",
                ["not_connected"],
                "Grid status: outage values",
                "Netzstatus: Werte bei Ausfall",
            ),
            Option(
                "backup_states",
                "list",
                ["generator", "shore_power"],
                "Grid status: backup power values",
                "Netzstatus: Werte bei Notstrom",
            ),
            Option(
                "price_markup",
                "float",
                0.0,
                "Markup on market price (per kWh)",
                "Aufschlag auf den Börsenpreis (je kWh)",
            ),
            Option(
                "price_vat", "float", 0.0, "VAT on market price (%)", "USt. auf den Börsenpreis (%)"
            ),
            Option(
                "price_cheap",
                "float",
                0.0,
                "Cheap below (end price per kWh, 0 = no line)",
                "Günstig unter (Endpreis je kWh, 0 = keine Linie)",
            ),
            Option(
                "price_expensive",
                "float",
                0.0,
                "Expensive above (end price per kWh, 0 = no line)",
                "Teuer über (Endpreis je kWh, 0 = keine Linie)",
            ),
            Option("currency", "str", "€", "Currency symbol", "Währungszeichen"),
        ),
        help_en="Works with evcc, Victron, SolarEdge, Fronius … – only the sensors matter.",
        help_de="Geht mit evcc, Victron, SolarEdge, Fronius … – es zählen nur die Sensoren.",
    ),
    Module(
        "heating",
        "Heating",
        "Heizung",
        "heat-pump",
        ("overview", "heating"),
        roles=(
            R("compressor", f"{B} {S}", "Compressor running", "Verdichter läuft"),
            R("compressor_frequency", S, "Compressor frequency", "Verdichter-Frequenz"),
            R("outdoor_temperature", S, "Outdoor sensor", "Außenfühler"),
            R("outdoor_average", S, "Outdoor average (24 h)", "Außen 24 h"),
            R("hot_water", S, "Hot water temperature", "Warmwasser"),
            R("supply", S, "Supply (heat pump)", "Vorlauf (Wärmepumpe)"),
            R("return", S, "Return (heat pump)", "Rücklauf (Wärmepumpe)"),
            R("flow", S, "Flow rate", "Durchfluss"),
            R("power", S, "Electric power", "Elektrische Leistung"),
            R("cop", S, "COP (current)", "Arbeitszahl (aktuell)"),
            R("cop_total", S, "COP (total)", "Arbeitszahl (gesamt)"),
            R("runtime", S, "Compressor run time", "Verdichter-Laufzeit"),
            R("starts", S, "Compressor starts", "Verdichter-Starts"),
            R("degree_minutes", "sensor number", "Degree minutes", "Gradminuten"),
            R(
                "degree_minutes_start",
                "sensor number",
                "Compressor start (degree minutes)",
                "Verdichter-Start (Gradminuten)",
            ),
            R("aux_power", S, "Auxiliary heater power", "Heizstab-Leistung"),
            R("aux_running", B, "Auxiliary heater running", "Heizstab läuft"),
            R("aux_runtime", S, "Auxiliary heater run time", "Heizstab-Laufzeit"),
            R(
                "aux_runtime_hot_water",
                S,
                "Aux. heater run time (hot water)",
                "Heizstab-Laufzeit (Warmwasser)",
            ),
            R("energy_produced", S, "Heat produced (total)", "Wärme erzeugt (gesamt)"),
            R("energy_used", S, "Electricity used (total)", "Strom verbraucht (gesamt)"),
            R("energy_heating", S, "Heat for heating (meter)", "Wärme Heizen (Zähler)"),
            R(
                "energy_heating_aux",
                S,
                "Heat for heating incl. aux. (meter)",
                "Wärme Heizen inkl. Heizstab (Zähler)",
            ),
            R("energy_hot_water", S, "Heat for hot water (meter)", "Wärme Warmwasser (Zähler)"),
            R(
                "energy_hot_water_aux",
                S,
                "Heat for hot water incl. aux. (meter)",
                "Wärme Warmwasser inkl. Heizstab (Zähler)",
            ),
            R("hourly_produced", S, "Heat produced last hour", "Wärme erzeugt letzte Stunde"),
            R("hourly_used", S, "Electricity used last hour", "Strom verbraucht letzte Stunde"),
            R(
                "hourly_aux",
                S,
                "Aux. heater last hour (heating)",
                "Heizstab letzte Stunde (Heizen)",
            ),
            R(
                "hourly_aux_hot_water",
                S,
                "Aux. heater last hour (hot water)",
                "Heizstab letzte Stunde (Warmwasser)",
            ),
            R("brine_in", S, "Brine in", "Sole ein"),
            R("brine_out", S, "Brine out", "Sole aus"),
            R("brine_delta_target", S, "Brine spread target", "Sole-Spreizung Soll"),
            R("brine_pump", S, "Brine pump speed", "Solepumpe"),
            R("solar_thermal", B, "Solar thermal running", "Solarthermie läuft"),
            R("system", "climate", "Heating system (display)", "Heizsystem (Anzeige)"),
            R(
                "buffers",
                S,
                "Storage temperatures",
                "Speicher-Temperaturen",
                kind="items",
                fields=(R("entity", S, "Temperature", "Temperatur"),),
            ),
            R(
                "circuits",
                S,
                "Heating circuits",
                "Heizkreise",
                kind="items",
                fields=(
                    R("supply", S, "Supply", "Vorlauf"),
                    R("target", S, "Supply target", "Vorlauf Soll"),
                    R("return", S, "Return", "Rücklauf"),
                    R(
                        "offset",
                        "number sensor input_number",
                        "Offset (display)",
                        "Offset (Anzeige)",
                    ),
                    R("curve", "number sensor input_number", "Curve (display)", "Kurve (Anzeige)"),
                ),
            ),
            R(
                "switches",
                SWITCH,
                "Switches (pumps …)",
                "Schalter (Pumpen …)",
                kind="items",
                fields=(C("entity", SWITCH, "Switch", "Schalter"),),
            ),
            R(
                "climates",
                "climate",
                "Air conditioners",
                "Klimageräte",
                kind="items",
                fields=(C("entity", "climate", "Climate", "Klima"),),
            ),
        ),
        help_en="Heat pump values and air conditioners. Settings of the heat pump itself are "
        "only shown, never changed.",
        help_de="Werte der Wärmepumpe und Klimageräte. Einstellungen der Wärmepumpe selbst werden "
        "nur angezeigt, nie geändert.",
    ),
    Module(
        "car",
        "Car",
        "Auto",
        "car-electric",
        ("overview", "car"),
        roles=(
            R("soc", S, "Battery level", "Akkustand"),
            R("range", S, "Range", "Reichweite"),
            R("charging", B, "Charging", "Lädt"),
            R("connected", B, "Plugged in", "Angesteckt"),
            R("charge_power", S, "Charging power", "Ladeleistung"),
            R("charge_current", S, "Charging current", "Ladestrom"),
            R("phases", S, "Active phases", "Aktive Phasen"),
            R("remaining", S, "Time to full", "Restdauer"),
            R("session_energy", S, "Energy this session", "Energie dieser Ladung"),
            R("session_price", S, "Price this session", "Preis dieser Ladung"),
            R("limit", S, "Effective charge limit", "Wirksames Ladeziel"),
            R("pv_action", S, "PV action (evcc)", "PV-Aktion (evcc)"),
            R("plan_active", B, "Charging plan active", "Ladeplan aktiv"),
            R("energy", S, "Charging meter (total)", "Ladezähler (gesamt)"),
            C("mode", "select input_select", "Charge mode", "Lademodus"),
            C("limit_soc", "number input_number", "Charge target", "Ladeziel"),
            C("climate", "climate", "Climate", "Klima"),
            C("lock", "lock", "Doors", "Türen"),
            C("wake", "button", "Wake up", "Aufwecken"),
            C("flash", "button", "Flash lights", "Lichthupe"),
        ),
        help_en="Loadpoint values as evcc provides them, plus the car's own integration. "
        "Trips and charging history need TeslaMate (TESLAMATE_DB_URL in .env).",
        help_de="Ladepunkt-Werte wie von evcc, dazu die Integration des Autos. Fahrten und "
        "Ladeverlauf brauchen TeslaMate (TESLAMATE_DB_URL in der .env).",
    ),
    Module(
        "camera",
        "Camera",
        "Kamera",
        "cctv",
        ("overview", "camera"),
        roles=(
            R("camera", "camera", "Camera", "Kamera"),
            R("camera_tele", "camera", "Second lens", "Zweites Objektiv"),
            R(
                "detections",
                B,
                "Detections",
                "Erkennungen",
                kind="items",
                fields=(R("entity", B, "Sensor", "Sensor"),),
                help_en="Person, vehicle, animal, motion … – the first one is “person”.",
                help_de="Person, Fahrzeug, Tier, Bewegung … – die erste gilt als „Person“.",
            ),
            R("day_night", S, "Day/night mode", "Tag/Nacht"),
            C("floodlight", "light switch", "Floodlight", "Flutlicht"),
            C("siren", "siren switch", "Siren", "Sirene"),
            C(
                "controls",
                SWITCH + " select number",
                "More controls",
                "Weitere Schalter",
                kind="many",
            ),
        ),
        options=(
            Option(
                "device",
                "str",
                "",
                "Reolink device name",
                "Reolink-Gerätename",
                help_en="Prefix of the camera's entities (button.<name>_ptz_left …): adds "
                "pan/tilt, zoom, night vision and the camera's switches.",
                help_de="Vorsilbe der Entitäten (button.<name>_ptz_left …): ergänzt Schwenken, "
                "Zoom, Nachtsicht und die Schalter der Kamera.",
            ),
            Option("stream", "str", "", "go2rtc stream (live view)", "go2rtc-Stream (Live-Bild)"),
            Option(
                "stream_tele",
                "str",
                "",
                "go2rtc stream of the second lens",
                "go2rtc-Stream des zweiten Objektivs",
            ),
            Option("talk", "str", "", "go2rtc stream for talk-back", "go2rtc-Stream zum Sprechen"),
        ),
        help_en="Live view and talk-back need go2rtc (live: in dashboard.yaml), playback needs "
        "the NAS settings in .env.",
        help_de="Live-Bild und Sprechen brauchen go2rtc (live: in dashboard.yaml), die Wiedergabe "
        "den NAS-Zugang in der .env.",
    ),
    Module(
        "babycam",
        "Baby monitor",
        "Babyphone",
        "baby-face-outline",
        ("overview", "babycam"),
        roles=(
            R("camera", "camera", "Camera", "Kamera"),
            C(
                "active",
                "input_boolean switch",
                "Baby monitor on",
                "Babyphone an",
                help_en="Helper that arms the baby monitor (card on top of the overview).",
                help_de="Helfer, der das Babyphone scharf schaltet (Karte oben auf der Übersicht).",
            ),
            R("crying", B, "Crying", "Weinen"),
            R("motion", B, "Motion", "Bewegung"),
            R("person", B, "Person", "Person"),
            R("animal", B, "Animal", "Tier"),
            R("day_night", S, "Day/night mode", "Tag/Nacht"),
            C("cry_sensitivity", "number", "Cry sensitivity", "Empfindlichkeit Weinen"),
            C("motion_sensitivity", "number", "Motion sensitivity", "Empfindlichkeit Bewegung"),
        ),
        options=(
            Option(
                "device",
                "str",
                "",
                "Reolink device name",
                "Reolink-Gerätename",
                help_en="Prefix of the camera's entities (button.<name>_ptz_left …): adds "
                "pan/tilt, zoom, night vision and the camera's switches.",
                help_de="Vorsilbe der Entitäten (button.<name>_ptz_left …): ergänzt Schwenken, "
                "Zoom, Nachtsicht und die Schalter der Kamera.",
            ),
            Option("stream", "str", "", "go2rtc stream (live view)", "go2rtc-Stream (Live-Bild)"),
            Option("talk", "str", "", "go2rtc stream for talk-back", "go2rtc-Stream zum Sprechen"),
        ),
    ),
    Module(
        "rooms",
        "Rooms",
        "Räume",
        "floor-plan",
        ("overview", "rooms"),
        help_en="Rooms with lights, blinds, scenes and thermostats – edited under “Rooms”.",
        help_de="Räume mit Licht, Rollos, Szenen und Thermostaten – unter „Räume“ bearbeiten.",
    ),
    Module(
        "appliances",
        "Appliances",
        "Geräte",
        "washing-machine",
        ("overview", "devices"),
        roles=(
            R(
                "appliances",
                "",
                "Appliances",
                "Geräte",
                kind="items",
                fields=(
                    C("switch", SWITCH, "Power switch", "Schalter"),
                    R(
                        "state",
                        S,
                        "Program state",
                        "Programmstatus",
                        help_en="Washer/dryer/dishwasher state sensor.",
                        help_de="Statussensor von Waschmaschine, Trockner, Spüler.",
                    ),
                    R("program", S, "Program", "Programm"),
                    R("remaining", S, "Minutes left", "Restminuten"),
                    R("progress", S, "Progress (%)", "Fortschritt (%)"),
                    R("power", S, "Power", "Leistung"),
                    R("energy", S, "Energy (today or session)", "Energie (heute/Waschgang)"),
                    R("runtime", S, "Run time today (h)", "Laufzeit heute (h)"),
                    R(
                        "alert",
                        "binary_sensor input_boolean",
                        "Needs attention",
                        "Braucht Aufmerksamkeit",
                        help_en="E.g. water tank full – shown as a notice on the overview.",
                        help_de="Z. B. Wassertank voll – erscheint als Hinweis auf der Übersicht.",
                    ),
                    R("values", S, "More values", "Weitere Werte", kind="many"),
                    C(
                        "controls",
                        SWITCH + " automation input_number number input_datetime "
                        "select input_select timer",
                        "More controls",
                        "Weitere Schalter",
                        kind="many",
                    ),
                ),
                texts=(("alert_text", "Notice text", "Hinweistext"),),
            ),
        ),
        help_en="Anything that “runs”: washer, coffee machine, dehumidifier, pump … It appears "
        "under “Running now” while switched on or busy.",
        help_de="Alles, was „läuft“: Waschmaschine, Kaffeemaschine, Entfeuchter, Pumpe … "
        "Erscheint unter „Läuft gerade“, solange es an ist oder arbeitet.",
    ),
    Module(
        "vacuum",
        "Robot vacuum",
        "Staubsauger",
        "robot-vacuum",
        ("overview", "devices"),
        help_en="Robot vacuums (Dreame and similar with room segments) are set up under "
        "`vacuum:` in dashboard.yaml.",
        help_de="Saugroboter (Dreame u. ä. mit Raum-Segmenten) stehen unter `vacuum:` in "
        "dashboard.yaml.",
    ),
    Module(
        "printer",
        "3D printer",
        "3D-Drucker",
        "printer-3d",
        ("overview", "devices"),
        roles=(
            R(
                "printer",
                S,
                "Print status sensor",
                "Druckstatus-Sensor",
                help_en="Bambu Lab integration: sensor.<printer>_print_status – the other "
                "sensors and buttons of the printer are found from its name.",
                help_de="Bambu-Lab-Integration: sensor.<drucker>_print_status – die übrigen "
                "Sensoren und Knöpfe findet das Dashboard über den Namen.",
                derived=(
                    "sensor.{prefix}_*",
                    "binary_sensor.{prefix}_*",
                    "camera.{prefix}_*",
                    "image.{prefix}_*",
                ),
            ),
            C("buttons", "button", "Pause/resume/stop", "Pause/Weiter/Abbrechen", kind="many"),
            C("lights", "light", "Lights", "Lichter", kind="many"),
            C("fans", "fan", "Fans", "Lüfter", kind="many"),
            R("camera", "camera image", "Camera", "Kamera"),
        ),
    ),
    Module(
        "laser",
        "Laser engraver",
        "Laser",
        "laser-pointer",
        ("devices",),
        roles=(
            C(
                "switch",
                SWITCH,
                "Power switch",
                "Schalter",
                help_en="Smart plug of the laser (optional).",
                help_de="Steckdose des Lasers (optional).",
            ),
            R("power", S, "Power", "Leistung"),
        ),
        options=(
            Option(
                "host",
                "str",
                "",
                "Address of the laser",
                "Adresse des Lasers",
                help_en="GRBL on an ESP32 (Grbl_Esp32/ESP3D web interface): IP or host name. "
                "The dashboard reads the status over the telnet data port – state, progress "
                "of a job from the SD card and when it ends.",
                help_de="GRBL auf einem ESP32 (Grbl_Esp32/ESP3D-Weboberfläche): IP oder "
                "Hostname. Das Dashboard liest den Status über den Telnet-Datenport – Zustand, "
                "Fortschritt eines Auftrags von der SD-Karte und wann er fertig ist.",
            ),
            Option(
                "port",
                "int",
                8080,
                "Telnet data port",
                "Telnet-Datenport",
                help_en="Shown in the web interface ([ESP420] → Data port).",
                help_de="Steht in der Weboberfläche ([ESP420] → Data port).",
            ),
        ),
        help_en="Laser engraver with GRBL firmware: running or not, progress and estimated end.",
        help_de="Lasergravierer mit GRBL-Firmware: läuft oder nicht, Fortschritt und "
        "voraussichtliches Ende.",
    ),
    Module(
        "pool",
        "Pool",
        "Pool",
        "pool",
        ("devices",),
        roles=(
            C("pump", "switch", "Pump", "Pumpe"),
            R("runtime", S, "Pump run time today (h)", "Laufzeit heute (h)"),
            C("target", "input_number number", "Daily target (h)", "Tagesziel (h)"),
            C("timers", "timer", "Timers", "Timer", kind="many"),
            C("winter", "input_boolean", "Winter mode", "Wintermodus"),
            C("automations", "automation", "Automations", "Automationen", kind="many"),
            C("light", "light switch", "Light", "Licht"),
            R("values", S, "Water values", "Wasserwerte", kind="many"),
        ),
    ),
    Module(
        "pets",
        "Pets",
        "Tiere",
        "paw",
        ("overview", "pets"),
        roles=(
            R(
                "pets",
                "",
                "Pets",
                "Tiere",
                kind="items",
                fields=(
                    R("tracker", "device_tracker person", "Tracker", "Tracker"),
                    R("presence", B, "Inside (cat flap)", "Drinnen (Katzenklappe)"),
                    R("battery", S, "Battery", "Batterie", kind="many"),
                ),
                texts=(("kind", "Kind (dog, cat …)", "Art (dog, cat …)"),),
            ),
        ),
        help_en="The dashboard records outings from the history (cat flap off = outside, tracker"
        " not home = out) in data/pets.json, so the statistics reach back further than Home"
        " Assistant's recorder. Trackers: distance only, no positions; faster than 20 km/h counts"
        " as a trip.",
        help_de="Das Dashboard schreibt Ausflüge aus dem Verlauf mit (Katzenklappe aus = draußen,"
        " Tracker nicht zuhause = unterwegs), in data/pets.json – so reicht die Statistik weiter"
        " zurück als der Recorder von Home Assistant. Tracker: nur die Strecke, keine Positionen;"
        " schneller als 20 km/h zählt als Fahrt.",
    ),
    Module(
        "waste",
        "Waste collection",
        "Müllabfuhr",
        "trash-can",
        ("overview",),
        roles=(
            R("days", S, "Days until next collection", "Tage bis zur Abholung"),
            R(
                "schedules",
                S,
                "Waste Collection Schedule sensors",
                "Waste-Collection-Sensoren",
                kind="many",
                help_en="HACS “Waste Collection Schedule”: sensors with dates as attributes.",
                help_de="HACS „Waste Collection Schedule“: Sensoren mit Terminen als Attributen.",
            ),
        ),
    ),
    Module(
        "notices",
        "Notices",
        "Hinweise",
        "bell-ring",
        ("overview",),
        roles=(
            R(
                "notices",
                "",
                "Notices",
                "Hinweise",
                kind="items",
                fields=(R("entity", "", "Entity", "Entität"),),
                texts=(
                    (
                        "when",
                        "When (on, below 20, above 30, = value)",
                        "Wann (on, below 20, above 30, = Wert)",
                    ),
                    ("text", "Hint below the title", "Hinweis unter dem Titel"),
                ),
                help_en="Shown on top of the overview while the condition holds, e.g. a low "
                "battery.",
                help_de="Steht oben auf der Übersicht, solange die Bedingung gilt, z. B. eine "
                "schwache Batterie.",
            ),
        ),
    ),
    Module(
        "automation",
        "Light & blind automation",
        "Licht- und Rolloautomatik",
        "auto-mode",
        ("overview",),
        roles=(
            C("light_auto", "input_boolean", "Light automation on", "Lichtautomatik an"),
            C("light_pause", "input_boolean", "Light automation paused", "Lichtautomatik Pause"),
            R("light_phase", S, "Light phase", "Lichtphase"),
            R("light_brightness", S, "Target brightness", "Zielhelligkeit"),
            R("light_color_temp", S, "Colour temperature", "Farbtemperatur"),
            C("lights_off_at", "input_datetime", "Lights off at", "Licht aus um"),
            C("lights_off_early", "input_datetime", "Lights off early at", "Licht früher aus um"),
            R("outdoor_light", S, "Outdoor brightness", "Außenhelligkeit"),
            R("indoor_light", S, "Indoor brightness", "Innenhelligkeit"),
            R("bright_outside", B, "Bright outside", "Draußen hell"),
            R("dark_inside", B, "Dark inside", "Drinnen dunkel"),
            C("sleep_in", "input_boolean", "Sleep in", "Ausschlafen"),
            C("wake_light", "input_boolean", "Wake light (workdays)", "Wecklicht (Werktage)"),
            C(
                "wake_light_weekend",
                "input_boolean",
                "Wake light (weekend)",
                "Wecklicht (Wochenende)",
            ),
            C("wake_workday", "input_datetime", "Wake-up time workdays", "Aufstehen Werktag"),
            C("wake_weekend", "input_datetime", "Wake-up time weekend", "Aufstehen Wochenende"),
            R("wake_script", "script", "Wake light script (display)", "Wecklicht-Skript (Anzeige)"),
            C("wake_lamp", "light", "Wake light lamp", "Wecklicht-Lampe"),
            R("workday_today", B, "Workday today", "Heute Werktag"),
            R("workday_tomorrow", B, "Workday tomorrow", "Morgen Werktag"),
            C("blind_auto", "input_boolean", "Blind automation on", "Rolloautomatik an"),
            C("blind_pause", "input_boolean", "Blind automation paused", "Rolloautomatik Pause"),
            R("blind_position", "input_select", "Blind position (display)", "Rollostand (Anzeige)"),
            R("blind_guard", B, "Blind protection (wind/rain)", "Rolloschutz (Wind/Regen)"),
            C("blinds", "cover", "Blinds", "Rollos", kind="many"),
            R("temperature", S, "Outdoor temperature", "Außentemperatur"),
            R("wind_gust", S, "Wind gust", "Böen"),
            R("rain_rate", S, "Rain rate", "Regenrate"),
        ),
        help_en="Shows and adjusts the helpers of a light/blind automation that runs in Home "
        "Assistant (see docs/automation.md). The dashboard itself switches nothing on its own.",
        help_de="Zeigt und stellt die Helfer einer Licht-/Rolloautomatik, die in Home Assistant "
        "läuft (siehe docs/automation.md). Das Dashboard selbst schaltet nichts von allein.",
    ),
    Module(
        "plants",
        "Plants",
        "Pflanzen",
        "sprout",
        ("plants",),
        help_en="Soil moisture sensors, set up under `plants:` in dashboard.yaml.",
        help_de="Bodenfeuchte-Fühler, eingetragen unter `plants:` in dashboard.yaml.",
    ),
    Module(
        "server",
        "Server",
        "Server",
        "server",
        ("server",),
        env_only=True,
        help_en="Proxmox and Docker hosts (read only), set up in .env.",
        help_de="Proxmox und Docker-Hosts (nur lesen), Zugang in der .env.",
    ),
    Module(
        "network",
        "Network",
        "Netzwerk",
        "lan",
        ("network",),
        env_only=True,
        help_en="OPNsense, UniFi, Pi-hole, Speedtest Tracker and Shelly devices (read only).",
        help_de="OPNsense, UniFi, Pi-hole, Speedtest Tracker und Shellys (nur lesen).",
    ),
    Module(
        "mesh",
        "MeshCore",
        "MeshCore",
        "radio-tower",
        ("mesh",),
        env_only=True,
        help_en="MeshCore companion radio over WiFi, set up under `mesh:` in dashboard.yaml.",
        help_de="MeshCore-Companion im WLAN, eingetragen unter `mesh:` in dashboard.yaml.",
    ),
)

BY_KEY: dict[str, Module] = {m.key: m for m in MODULES}

# Pages and the modules behind them; a page shows when one of its modules is on
PAGE_MODULES: dict[str, tuple[str, ...]] = {}
for _m in MODULES:
    for _p in _m.pages:
        if _p != "overview":
            PAGE_MODULES.setdefault(_p, ())
            PAGE_MODULES[_p] = (*PAGE_MODULES[_p], _m.key)


# ---- Walking a module configuration ---------------------------------------------------------


def _ids(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str) and v]
    return []


def walk(module: Module, entities: dict[str, Any]):
    """Yield (role, entity_id) for every entity the module configuration names."""
    for role in module.roles:
        value = entities.get(role.key)
        if role.kind == "items":
            for item in value or []:
                if not isinstance(item, dict):
                    continue
                for f in role.fields:
                    for eid in _ids(item.get(f.key)):
                        yield f, eid
        else:
            for eid in _ids(value):
                yield role, eid


def derived_patterns(role: Role, entity_id: str) -> list[str]:
    """Glob patterns a role adds for its entity (e.g. all sensors of the printer)."""
    if not role.derived:
        return []
    obj = entity_id.split(".", 1)[1]
    # sensor.a1_xyz_print_status → prefix a1_xyz
    prefix = obj.rsplit("_print_status", 1)[0] if obj.endswith("_print_status") else obj
    return [p.format(prefix=prefix) for p in role.derived]


def schema() -> dict:
    """Registry as JSON for the setup editor."""

    def role(r: Role) -> dict:
        out = {
            "key": r.key,
            "domains": list(r.domains),
            "kind": r.kind,
            "control": r.control,
            "label": {"en": r.en, "de": r.de},
        }
        if r.help_en:
            out["help"] = {"en": r.help_en, "de": r.help_de}
        if r.fields:
            out["fields"] = [role(f) for f in r.fields]
        if r.texts:
            out["texts"] = [{"key": k, "label": {"en": en, "de": de}} for k, en, de in r.texts]
        return out

    return {
        "modules": [
            {
                "key": m.key,
                "label": {"en": m.en, "de": m.de},
                "icon": m.icon,
                "pages": list(m.pages),
                "env_only": m.env_only,
                "help": {"en": m.help_en, "de": m.help_de} if m.help_en else None,
                "roles": [role(r) for r in m.roles],
                "options": [
                    {
                        "key": o.key,
                        "type": o.type,
                        "default": o.default,
                        "label": {"en": o.en, "de": o.de},
                        "help": {"en": o.help_en, "de": o.help_de} if o.help_en else None,
                    }
                    for o in m.options
                ],
            }
            for m in MODULES
        ],
        "services": {d: sorted(s) for d, s in DOMAIN_SERVICES.items()},
    }
