"""Temperatursensoren des Proxmox-Hosts über hwmon (sysfs). Nur lesend.

Wie im Tradebot (`agent/monitoring/sensors.py`): im LXC zeigt /sys/class/hwmon die Sensoren des
Hosts, dazu der CPU-Takt aus cpufreq. Ein Hintergrund-Takt merkt sich die Werte für einen
Verlauf über 24 Stunden (nur im Speicher, nach einem Neustart beginnt er neu).
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from homedash.lan import log

SAMPLE_S = 300
HISTORY_LEN = 24 * 3600 // SAMPLE_S
# AMD nennt 95 °C als Obergrenze der CPU; darüber gilt sie als heiß (wie im Tradebot)
CPU_TEMP_C_MAX = 90

# Treiber → was der Sensor misst
KINDS = {
    "k10temp": "cpu",
    "zenpower": "cpu",
    "coretemp": "cpu",
    "nvme": "nvme",
    "spd5118": "ram",
    "amdgpu": "gpu",
}
# Der eine Wert je Treiber, der für das Bauteil als Ganzes steht (sonst der höchste)
MAIN_LABELS = {"cpu": ("Tctl", "Tdie", "Package id 0"), "nvme": ("Composite",)}
# Reihenfolge der Kacheln und Reihen im Verlauf
SUMMARY = ("cpu", "nvme", "ram", "gpu")


@dataclass(frozen=True)
class Reading:
    chip: str
    label: str
    temp_c: float

    @property
    def kind(self) -> str:
        return KINDS.get(self.chip.split("_")[0], "other")


def read_hwmon(base: Path) -> list[Reading]:
    """Alle lesbaren Temperaturwerte. Fehlt das Verzeichnis oder ein Wert, fehlt er eben."""
    out = []
    try:
        chips = sorted(base.iterdir())
    except OSError:
        return out
    for chip in chips:
        try:
            name = (chip / "name").read_text().strip()
            inputs = sorted(chip.glob("temp*_input"))
        except OSError:
            continue
        for path in inputs:
            try:
                milli = int(path.read_text().strip())
            except (OSError, ValueError):
                continue
            label_file = path.with_name(path.name.replace("_input", "_label"))
            try:
                label = label_file.read_text().strip()
            except OSError:
                label = ""
            out.append(Reading(name, label, milli / 1000))
    return out


def hottest(readings: list[Reading], kind: str) -> float | None:
    """Temperatur eines Bauteils: der dafür maßgebliche Sensor, bei mehreren Bauteilen (z. B. zwei
    NVMe) das wärmste."""
    mine = [r for r in readings if r.kind == kind]
    main = [r for r in mine if r.label in MAIN_LABELS.get(kind, ())]
    chosen = main or mine
    return max((r.temp_c for r in chosen), default=None)


def read_freq(base: Path) -> dict[str, int | None]:
    """Mittlerer und höchster aktueller Takt aller Kerne in MHz (cpufreq meldet kHz)"""
    vals = []
    for path in base.glob("cpu[0-9]*/cpufreq/scaling_cur_freq"):
        try:
            vals.append(int(path.read_text().strip()))
        except (OSError, ValueError):
            continue
    if not vals:
        return {"freq": None, "freq_max": None}
    return {"freq": round(sum(vals) / len(vals) / 1000), "freq_max": round(max(vals) / 1000)}


def summary(hwmon: Path, cpu: Path) -> dict[str, Any]:
    readings = read_hwmon(hwmon)
    return {
        **{f"{kind}_c": hottest(readings, kind) for kind in SUMMARY},
        "cpu_c_max": CPU_TEMP_C_MAX,
        **read_freq(cpu),
        "sensors": [
            {"chip": r.chip, "label": r.label, "kind": r.kind, "temp_c": r.temp_c} for r in readings
        ],
    }


class HostSensors:
    def __init__(
        self,
        hwmon: Path = Path("/sys/class/hwmon"),
        cpu: Path = Path("/sys/devices/system/cpu"),
    ):
        self._hwmon = hwmon
        self._cpu = cpu
        self._history: deque[dict] = deque(maxlen=HISTORY_LEN)

    def sample(self) -> None:
        data = summary(self._hwmon, self._cpu)
        point = {kind: data[f"{kind}_c"] for kind in SUMMARY if data[f"{kind}_c"] is not None}
        if point:
            self._history.append({"t": int(time.time() * 1000), **point})

    async def run(self) -> None:
        while True:
            try:
                await asyncio.to_thread(self.sample)
            except Exception:  # noqa: BLE001 – der Takt darf nicht stehen bleiben
                log.exception("Temperatursensoren nicht gelesen")
            await asyncio.sleep(SAMPLE_S)

    async def snapshot(self) -> dict[str, Any]:
        # sysfs zu lesen kostet kaum etwas: jede Anfrage bekommt eine frische Momentaufnahme
        data = await asyncio.to_thread(summary, self._hwmon, self._cpu)
        return {**data, "history": list(self._history)}
