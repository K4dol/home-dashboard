import pytest

from homedash.config import DashboardConfig
from homedash.policy import Policy, PolicyError
from homedash.setup import access, check_config, client_config, pages

P = Policy(["number.offset_*", "sensor.pv"], ["light.wohn*", "switch.pool"])


def test_entity_patterns():
    assert P.entity_allowed("light.wohnzimmer")
    assert not P.entity_allowed("light.kueche")
    assert not P.entity_allowed("lock.haustuer")


def test_readonly_stays_visible():
    assert P.entity_allowed("number.offset_s1")
    assert not P.may_control("number.offset_s1")


def test_allowed_call():
    P.check_call("light", "turn_on", ["light.wohnzimmer"], {"brightness_pct": 40})
    P.check_call("switch", "toggle", ["switch.pool"], {})


@pytest.mark.parametrize(
    ("domain", "service", "ids", "data"),
    [
        ("light", "reload", ["light.wohnzimmer"], {}),  # service not allowed for the domain
        ("homeassistant", "restart", ["light.wohnzimmer"], {}),
        ("light", "turn_on", ["light.kueche"], {}),  # entity not configured
        ("light", "turn_on", ["switch.pool"], {}),  # domain does not match
        ("light", "turn_on", [], {}),  # no target
        ("light", "turn_on", ["light.wohnzimmer"], {"area_id": "kueche"}),  # smuggled target
        ("light", "turn_on", ["light.wohnzimmer"], {"entity_id": "light.kueche"}),
        ("number", "set_value", ["number.offset_s1"], {"value": 3}),  # display only
    ],
)
def test_rejected_calls(domain, service, ids, data):
    with pytest.raises(PolicyError):
        P.check_call(domain, service, ids, data)


CFG = DashboardConfig(
    modules={
        "energy": {
            "entities": {
                "pv_power": "sensor.pv",
                "pv_strings": [{"name": "East", "power": ["sensor.east_a", "sensor.east_b"]}],
            }
        },
        "car": {"entities": {"soc": "sensor.car_soc", "mode": "select.car_mode"}},
        "heating": {"enabled": False, "entities": {"compressor": "binary_sensor.compressor"}},
        "printer": {
            "entities": {
                "printer": "sensor.a1_x_print_status",
                "buttons": ["button.a1_x_pause_printing"],
            }
        },
    },
    rooms=[
        {
            "id": "living",
            "name": "Living",
            "lights": [{"entity": "light.ceiling"}],
            "sensors": [{"entity": "sensor.living_temp"}],
        }
    ],
)


def test_access_follows_roles():
    visible, control = access(CFG)
    assert {"sensor.pv", "sensor.east_a", "sensor.east_b", "sensor.car_soc"} <= visible
    assert {"select.car_mode", "light.ceiling", "button.a1_x_pause_printing"} <= control
    assert "sensor.living_temp" in visible
    # Modules that are off show nothing
    assert "binary_sensor.compressor" not in visible | control
    # Derived from the printer's status sensor
    assert "sensor.a1_x_*" in visible


def test_pages_follow_modules():
    assert set(pages(CFG)) == {"energy", "car", "devices", "rooms"}
    cc = client_config(CFG)
    assert set(cc["modules"]) == {"energy", "car", "printer", "rooms"}
    assert cc["rooms"][0]["id"] == "living"


@pytest.mark.parametrize(
    ("modules", "fragment"),
    [
        ({"nope": {}}, "Unbekanntes Modul"),
        ({"energy": {"entities": {"pv": "sensor.x"}}}, "unbekannte Rolle"),
        ({"energy": {"entities": {"pv_power": "light.x"}}}, "passt nicht"),
        ({"energy": {"entities": {"pv_power": "Sensor X"}}}, "keine Entität"),
        ({"energy": {"options": {"colour": 1}}}, "unbekannte Einstellung"),
    ],
)
def test_check_config(modules, fragment):
    with pytest.raises(ValueError, match=fragment):
        DashboardConfig(modules=modules)
    assert check_config(DashboardConfig()) == []


def test_notify_entities_are_visible():
    """The notifier only hears entities HA reports – everything a notification reads is visible."""
    cfg = DashboardConfig.model_validate(
        {
            "notify": {
                "camera": "camera.your_door",
                "events": {
                    "storm": {
                        "entity": "sensor.your_last_strike",
                        "to": "*",
                        "title": "Lightning {sensor.your_distance} km",
                        "body": "{sensor.your_strikes|names} strikes",
                        "when": "input_boolean.your_storm_alerts",
                        "camera": "camera.your_garden",
                        "nearer": {"entity": "sensor.your_distance", "title": "Closer"},
                        "clear": {"after_min": 30, "title": "Over", "body": "{sensor.your_gust}"},
                    }
                },
            }
        }
    )
    visible, controls = access(cfg)
    assert {
        "camera.your_door",
        "sensor.your_last_strike",
        "sensor.your_distance",
        "sensor.your_strikes",
        "input_boolean.your_storm_alerts",
        "camera.your_garden",
        "sensor.your_gust",
    } <= visible
    assert not controls
