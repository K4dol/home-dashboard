from pathlib import Path

from homedash.hostsensors import HostSensors, hottest, read_hwmon, summary


def _chip(base: Path, n: int, name: str, temps: dict[int, tuple[str | None, int | str]]) -> None:
    d = base / f"hwmon{n}"
    d.mkdir(parents=True)
    (d / "name").write_text(f"{name}\n")
    for i, (label, milli) in temps.items():
        (d / f"temp{i}_input").write_text(f"{milli}\n")
        if label is not None:
            (d / f"temp{i}_label").write_text(f"{label}\n")


def _host(tmp_path: Path) -> tuple[Path, Path]:
    """Abbild des echten Hosts (Ryzen, zwei NVMe, zwei DDR5-Riegel, Grafik onboard)"""
    hw = tmp_path / "hwmon"
    _chip(hw, 0, "r8169_0_400:00", {1: (None, 45000)})
    _chip(hw, 1, "nvme", {1: ("Composite", 34850), 2: ("Sensor 1", 34850)})
    _chip(hw, 2, "nvme", {1: ("Composite", 49850), 2: ("Sensor 1", 70850)})
    _chip(hw, 3, "k10temp", {1: ("Tctl", 59000), 3: ("Tccd1", 52875)})
    _chip(hw, 4, "spd5118", {1: (None, 45000)})
    _chip(hw, 5, "spd5118", {1: (None, 44250)})
    _chip(hw, 6, "amdgpu", {1: ("edge", 46000), 2: ("kaputt", "xx")})
    cpu = tmp_path / "cpu"
    for i, khz in enumerate([5_400_000, 1_400_000]):
        (cpu / f"cpu{i}" / "cpufreq").mkdir(parents=True)
        (cpu / f"cpu{i}" / "cpufreq" / "scaling_cur_freq").write_text(f"{khz}\n")
    return hw, cpu


def test_summary(tmp_path):
    hw, cpu = _host(tmp_path)
    s = summary(hw, cpu)
    assert s["cpu_c"] == 59, "Tctl, nicht der Einzelfühler eines CCD"
    assert s["nvme_c"] == 49.85, "wärmste NVMe nach „Composite“, nicht der heißere Einzelfühler"
    assert s["ram_c"] == 45 and s["gpu_c"] == 46
    assert s["freq"] == 3400 and s["freq_max"] == 5400
    assert len(s["sensors"]) == 10, "unlesbarer Wert fehlt einfach"
    assert {x["kind"] for x in s["sensors"]} == {"cpu", "nvme", "ram", "gpu", "other"}


def test_missing_dirs(tmp_path):
    assert read_hwmon(tmp_path / "fehlt") == []
    assert hottest([], "cpu") is None
    s = summary(tmp_path / "fehlt", tmp_path / "fehlt")
    assert s["cpu_c"] is None and s["freq"] is None and s["sensors"] == []


async def test_history(tmp_path):
    hw, cpu = _host(tmp_path)
    sensors = HostSensors(hw, cpu)
    sensors.sample()
    (hw / "hwmon3" / "temp1_input").write_text("61000\n")
    snap = await sensors.snapshot()
    assert snap["cpu_c"] == 61, "Momentaufnahme ist frisch"
    assert len(snap["history"]) == 1
    point = snap["history"][0]
    assert (
        point["cpu"] == 59
        and point["nvme"] == 49.85
        and set(point) == {"t", "cpu", "nvme", "ram", "gpu"}
    )

    empty = HostSensors(tmp_path / "fehlt", tmp_path / "fehlt")
    empty.sample()
    assert (await empty.snapshot())["history"] == []
