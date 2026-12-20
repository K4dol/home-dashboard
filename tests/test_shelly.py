import httpx
import pytest

from homedash.config import DashboardConfig, ShellyConfig
from homedash.ha import HAError
from homedash.policy import Policy
from homedash.setup import access
from homedash.shelly import KIND, Shellies, parse_registry

from .conftest import FakeHA

CFG = DashboardConfig(
    extra={
        "controls": ["switch.coffee_machine", "light.pool_licht", "switch.entfeuchter"],
        "entities": ["sensor.coffee_machine_power"],
    }
)

DEVICES = [
    {
        "id": "d-coffee",
        "identifiers": [["shelly", "98A316729384"]],
        "name": "Coffee machine",
        "name_by_user": None,
        "model": "Shelly 1PM Gen4",
        "configuration_url": "http://203.0.113.228",
    },
    # Pro 2: Hauptgerät mit Adresse, Ausgänge als eigene Geräte ohne Adresse
    {
        "id": "d-pro2",
        "identifiers": [["shelly", "EC6260915918"]],
        "name": "shellypro2-ec6260915918",
        "name_by_user": "Pool",
        "model": "Shelly Pro 2",
        "configuration_url": "http://203.0.113.164:80",
    },
    {
        "id": "d-pro2-1",
        "identifiers": [["shelly", "EC6260915918-switch:1"]],
        "name": "Output 1",
        "via_device_id": "d-pro2",
        "configuration_url": None,
    },
    {
        "id": "d-plug",
        "identifiers": [["shelly", "3494548FFAF5"]],
        "name": "Entfeuchter Plug",
        "model": "Shelly Plug E",
        "configuration_url": "http://203.0.113.116",
    },
    {
        "id": "d-ht",
        "identifiers": [["shelly", "083A8D3B13E0"]],
        "name": "Bad Sensor",
        "model": "Shelly Plus H&T",
        "configuration_url": "http://203.0.113.123",
    },
    {"id": "d-matter", "identifiers": [["matter", "x"]], "name": "Shelly 1PM Gen4"},
]


def ent(entity_id, uid, device, platform="shelly", category=None, **kw):
    return {
        "entity_id": entity_id,
        "unique_id": uid,
        "device_id": device,
        "platform": platform,
        "entity_category": category,
        "disabled_by": None,
        **kw,
    }


ENTITIES = [
    ent("switch.coffee_machine", "98A316729384-switch:0", "d-coffee"),
    ent("sensor.coffee_machine_power", "98A316729384-switch:0-power", "d-coffee"),
    ent("button.coffee_machine_restart", "98A316729384-reboot", "d-coffee", category="config"),
    ent(
        "switch.kitchen_coffee_machine_input_lock",
        "98A316729384-switch:0-switch_in_locked",
        "d-coffee",
        category="config",
        disabled_by="integration",
    ),
    ent("switch.pro2_licht", "EC6260915918-switch:1", "d-pro2-1"),
    ent(
        "light.pool_licht",
        "01KGM4",
        "d-pro2-1",
        platform="switch_as_x",
        options={"switch_as_x": {"entity_id": "switch.pro2_licht", "invert": False}},
    ),
    ent("switch.entfeuchter", "3494548FFAF5-relay_0", "d-plug"),
    ent("sensor.bad_temperature", "083A8D3B13E0-temperature:0-temperature", "d-ht"),
    ent("sensor.bad_battery", "083A8D3B13E0-devicepower:0-battery", "d-ht"),
    ent("switch.shelly_1pm_gen4", "ED58-MatterPlug-6-0", "d-matter", platform="matter"),
]


def test_parse_registry():
    devices, aliases = parse_registry(DEVICES, ENTITIES)
    assert set(devices) == {"98A316729384", "EC6260915918", "3494548FFAF5", "083A8D3B13E0"}
    coffee = devices["98A316729384"]
    assert coffee.host == "203.0.113.228" and coffee.gen == 2 and not coffee.battery
    assert coffee.channels == {"switch.coffee_machine": "switch:0"}
    # Einstellungen und Abgeschaltetes zählen nicht für die Erreichbarkeit
    assert coffee.entities == ["switch.coffee_machine", "sensor.coffee_machine_power"]
    pro2 = devices["EC6260915918"]
    assert pro2.name == "Pool" and pro2.host == "203.0.113.164"
    assert pro2.channels == {"switch.pro2_licht": "switch:1"}
    assert aliases == {"light.pool_licht": "switch.pro2_licht"}
    plug = devices["3494548FFAF5"]
    assert plug.gen == 1 and plug.channels == {"switch.entfeuchter": "relay:0"}
    assert devices["083A8D3B13E0"].battery


class FakeShelly:
    """Antwortet wie ein Shelly; `up=False` = nicht erreichbar."""

    def __init__(self):
        self.up = {"203.0.113.228": True, "203.0.113.164": True, "203.0.113.116": True}
        self.on = {"203.0.113.228": False, "203.0.113.164": True, "203.0.113.116": False}
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if not self.up.get(host):
            raise httpx.ConnectError("nicht erreichbar", request=request)
        self.requests.append(f"{host}{request.url.path}?{request.url.query.decode()}")
        path = request.url.path
        if path == "/rpc/Shelly.GetStatus":
            key = "switch:1" if host == "203.0.113.164" else "switch:0"
            return httpx.Response(200, json={key: {"output": self.on[host]}, "sys": {}})
        if path == "/status":
            return httpx.Response(200, json={"relays": [{"ison": self.on[host]}]})
        if path in ("/rpc/Switch.Set", "/relay/0"):
            on = request.url.params.get("on") or request.url.params.get("turn")
            self.on[host] = on in ("true", "on")
            return httpx.Response(200, json={"was_on": False})
        return httpx.Response(404)


@pytest.fixture
def shelly():
    return FakeShelly()


@pytest.fixture
def setup(tmp_path, shelly):
    ha = FakeHA(Policy(*access(CFG)))
    ha.registry_data = (DEVICES, ENTITIES)
    ha.raw = {
        "switch.coffee_machine": "off",
        "sensor.coffee_machine_power": "0.0",
        "switch.pro2_licht": "on",
        "light.pool_licht": "on",
        "switch.entfeuchter": "off",
        "sensor.bad_temperature": "21.0",
    }
    notes = []

    async def notify(kind, payload):
        notes.append((kind, payload))
        return 1

    http = httpx.AsyncClient(transport=httpx.MockTransport(shelly))
    s = Shellies(ha, ShellyConfig(), tmp_path / "shelly.json", notify=notify, http=http)
    ha.direct_switch = s.switch
    s.notes = notes
    return ha, s


def offline(ha, *entities):
    for e in entities:
        ha.raw[e] = "unavailable"


async def test_not_reachable_after_five_minutes_then_back(setup, shelly):
    ha, s = setup
    await s.refresh()
    await s.check(now=1000)
    offline(ha, "switch.coffee_machine", "sensor.coffee_machine_power")
    shelly.up["203.0.113.228"] = False
    await s.check(now=1060)
    await s.check(now=1300)
    assert s.notes == [], "kurze Aussetzer melden nicht"
    await s.check(now=1360)
    kind, note = s.notes[0]
    assert kind == KIND and note["title"] == "Coffee machine nicht erreichbar"
    assert "auch direkt nicht erreichbar" in note["body"]
    await s.check(now=1500)
    assert len(s.notes) == 1, "nur einmal"
    ha.raw["switch.coffee_machine"] = "off"
    await s.check(now=4960)
    assert s.notes[1][1]["title"] == "Coffee machine wieder erreichbar"
    assert "1 h" in s.notes[1][1]["body"]
    assert s.notes[0][1]["tag"] == s.notes[1][1]["tag"], "Entwarnung ersetzt die Meldung"


async def test_already_offline_on_first_start_is_not_reported(setup):
    ha, s = setup
    await s.refresh()
    offline(ha, "switch.entfeuchter")
    await s.check(now=1000)
    await s.check(now=5000)
    assert s.notes == []
    assert s.overview()["devices"][0]["name"] == "Entfeuchter Plug", "Ausfälle zuerst"


async def test_survives_restart(setup, tmp_path):
    ha, s = setup
    await s.refresh()
    await s.check(now=1000)
    offline(ha, "switch.coffee_machine", "sensor.coffee_machine_power")
    await s.check(now=1060)
    # Neustart mitten im Ausfall: Zeit läuft weiter, Meldung kommt trotzdem
    again = Shellies(ha, ShellyConfig(), tmp_path / "shelly.json", notify=s.notify, http=s._http)
    again.notes = s.notes
    await again.check(now=1400)
    assert s.notes and "seit" in s.notes[0][1]["body"]


async def test_ignore_and_battery(setup):
    ha, s = setup
    s.cfg = ShellyConfig(ignore=["coffee machine"])
    await s.refresh()
    await s.check(now=1000)
    offline(ha, "switch.coffee_machine", "sensor.coffee_machine_power", "sensor.bad_temperature")
    await s.check(now=1060)
    await s.check(now=9000)
    assert s.notes == []


async def test_switch_goes_to_ha_while_ha_reaches_the_shelly(setup, shelly):
    ha, s = setup
    await s.refresh()
    direct = await ha.call_service("switch", "turn_on", ["switch.coffee_machine"])
    assert direct is False and ha.calls[-1]["service"] == "turn_on"
    assert not any("Switch.Set" in r for r in shelly.requests)


async def test_switch_direct_when_ha_lost_the_shelly(setup, shelly):
    ha, s = setup
    await s.refresh()
    offline(ha, "switch.coffee_machine")
    assert await ha.call_service("switch", "turn_on", ["switch.coffee_machine"]) is True
    assert ha.calls == []
    assert "203.0.113.228/rpc/Switch.Set?id=0&on=true" in shelly.requests
    # Neuer Zustand geht gleich an den Browser, solange HA ihn nicht kennt
    assert ha.direct == {"switch.coffee_machine": {"on": True}}


async def test_switch_direct_alias_and_gen1(setup, shelly):
    ha, s = setup
    await s.refresh()
    offline(ha, "light.pool_licht", "switch.entfeuchter")
    assert await ha.call_service("light", "turn_on", ["light.pool_licht"], {"brightness_pct": 50})
    assert "203.0.113.164/rpc/Switch.Set?id=1&on=true" in shelly.requests
    assert await ha.call_service("switch", "toggle", ["switch.entfeuchter"]) is True
    assert "203.0.113.116/relay/0?turn=toggle" in shelly.requests


async def test_switch_direct_when_ha_fails(setup, shelly):
    ha, s = setup
    await s.refresh()

    async def broken(payload):
        raise HAError("Device communication error")

    ha._command = broken
    assert await ha.call_service("switch", "turn_off", ["switch.coffee_machine"]) is True
    assert "203.0.113.228/rpc/Switch.Set?id=0&on=false" in shelly.requests


async def test_both_ways_down_keeps_ha_error(setup, shelly):
    ha, s = setup
    await s.refresh()
    shelly.up["203.0.113.228"] = False

    async def broken(payload):
        raise HAError("Device communication error")

    ha._command = broken
    with pytest.raises(HAError):
        await ha.call_service("switch", "turn_on", ["switch.coffee_machine"])


async def test_direct_respects_policy(setup):
    ha, s = setup
    await s.refresh()
    offline(ha, "switch.pro2_licht")
    # Quelle des Pool-Lichts ist nicht freigegeben: weder über HA noch direkt
    with pytest.raises(Exception, match="nicht freigegeben"):
        await ha.call_service("switch", "turn_on", ["switch.pro2_licht"])


async def test_direct_states_only_for_lost_and_allowed(setup, shelly):
    ha, s = setup
    await s.refresh()
    await s.check(now=1000)
    assert ha.direct == {}, "HA kennt alles selbst"
    offline(ha, "light.pool_licht", "switch.pro2_licht", "switch.coffee_machine")
    await s.check(now=1060)
    # switch.pro2_licht ist nicht freigegeben und bleibt im Backend
    assert ha.direct == {"light.pool_licht": {"on": True}, "switch.coffee_machine": {"on": False}}
    assert ha.snapshot()["direct"] == ha.direct


async def test_own_host_wins(setup, shelly):
    ha, s = setup
    s.cfg = ShellyConfig(hosts={"ec6260915918": "198.51.100.171"})
    await s.refresh()
    assert s.devices["EC6260915918"].host == "198.51.100.171"
    shelly.up["198.51.100.171"] = True
    shelly.on["198.51.100.171"] = False
    offline(ha, "light.pool_licht")
    assert await ha.call_service("light", "turn_on", ["light.pool_licht"])
    assert "198.51.100.171/rpc/Switch.Set?id=1&on=true" in shelly.requests


async def test_overview(setup):
    _, s = setup
    await s.refresh()
    await s.check(now=1000)
    o = s.overview()
    assert o["route"] is True
    coffee = next(d for d in o["devices"] if d["name"] == "Coffee machine")
    assert coffee["ha"] is True and coffee["direct"] is True and coffee["channels"] == ["switch:0"]
    ht = next(d for d in o["devices"] if d["name"] == "Bad Sensor")
    assert ht["battery"] and ht["direct"] is None


def test_api_needs_network_page(logged_in, client):
    r = logged_in.get("/api/shelly")
    assert r.status_code == 200 and r.json()["devices"] == []
    client.post("/api/logout")
    assert client.get("/api/shelly").status_code == 401
