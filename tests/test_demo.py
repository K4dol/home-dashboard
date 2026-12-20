"""Demo mode: made-up values for the example configuration, never real systems."""

import asyncio
from datetime import datetime, timedelta
from pathlib import Path

from homedash.config import EnvSettings, load_config
from homedash.demo import DemoHA, sun
from homedash.policy import Policy
from homedash.setup import access

EXAMPLE = Path(__file__).parent.parent / "config" / "dashboard.example.yaml"


def demo_ha() -> DemoHA:
    cfg = load_config(EXAMPLE)
    ha = DemoHA(Policy(*access(cfg)), lambda: cfg)
    ha._build()
    return ha


def test_demo_drops_tokens_and_addresses(monkeypatch):
    monkeypatch.setenv("DEMO", "true")
    monkeypatch.setenv("TESLAMATE_DB_URL", "postgresql://user:secret@db.example/teslamate")
    monkeypatch.setenv("NAS_HOST", "nas.example")
    monkeypatch.setenv("PORT", "8099")
    e = EnvSettings(_env_file=None)
    assert e.teslamate_db_url.get_secret_value() == ""
    assert e.nas_host == ""
    assert e.port == 8099


def test_real_mode_keeps_settings(monkeypatch):
    monkeypatch.setenv("DEMO", "false")
    monkeypatch.setenv("NAS_HOST", "nas.example")
    assert EnvSettings(_env_file=None).nas_host == "nas.example"


def test_sun_never_complex():
    # 19:30 exactly used to give sin(π) < 0 and a complex power
    for minute in range(24 * 60):
        t = datetime(2026, 6, 1, minute // 60, minute % 60).timestamp()
        assert isinstance(sun(t), float)


def test_every_configured_sensor_has_statistics():
    ha = demo_ha()
    sensors = [eid for eid, (_, attrs) in ha.specs.items() if "unit_of_measurement" in attrs]
    assert "sensor.your_pv_roof_energy" in sensors
    end = datetime.now()
    data = asyncio.run(
        ha.statistics(sensors, end - timedelta(days=2), end, "hour", ["mean", "change"])
    )
    assert set(data) == set(sensors)


def test_daily_energy_roughly_balances():
    # PV + import + battery out − export − battery in ≈ house + car (energy pages add up)
    ha = demo_ha()
    end = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    ids = {
        "pv": "sensor.your_pv_roof_energy",
        "imp": "sensor.your_grid_import_energy",
        "exp": "sensor.your_grid_export_energy",
        "chg": "sensor.your_battery_charged_energy",
        "dis": "sensor.your_battery_discharged_energy",
    }
    data = asyncio.run(
        ha.statistics(list(ids.values()), end - timedelta(days=7), end, "day", ["change"])
    )
    total = {k: sum(r["change"] for r in data[eid]) for k, eid in ids.items()}
    home = total["pv"] + total["imp"] + total["dis"] - total["exp"] - total["chg"]
    assert 0 < home < 7 * 80


def test_compressor_cycles():
    ha = demo_ha()
    end = datetime.now()
    hist = asyncio.run(
        ha.history(["binary_sensor.your_compressor_running"], end - timedelta(hours=6), end)
    )
    states = {p["s"] for p in hist["binary_sensor.your_compressor_running"]}
    assert states == {"on", "off"}


def test_empty_config_file_means_default(monkeypatch):
    monkeypatch.setenv("CONFIG_FILE", "")
    assert EnvSettings(_env_file=None).config_file is None
