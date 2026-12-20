"""TeslaMate: Fahrten, Ladungen und Strecken direkt aus dessen PostgreSQL (Rolle nur mit SELECT).

Zeitstempel speichert TeslaMate als UTC ohne Zone; Monate rechnen wir in der Ortszeit des Servers. Der
Verbrauch kommt wie in TeslaMate aus der Reichweiten-Differenz × Wirkungsgrad des Autos.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import asyncpg

log = logging.getLogger("homedash.teslamate")


def local_zone() -> str:
    """IANA name of the server's time zone (TZ, else /etc/localtime), checked: it ends up in SQL."""
    name = os.environ.get("TZ", "").lstrip(":")
    if not name:
        try:
            name = str(Path("/etc/localtime").resolve()).split("zoneinfo/", 1)[1]
        except (IndexError, OSError):
            name = "UTC"
    try:
        ZoneInfo(name)
    except (KeyError, ValueError, OSError):  # ZoneInfoNotFoundError is a KeyError
        return "UTC"
    return name if re.fullmatch(r"[A-Za-z0-9_+\-/]{1,64}", name) else "UTC"


TZ = local_zone()
# Rasterweite der Karte: 1/1000 Grad ≈ 110 m Nord-Süd, 75 m Ost-West
GRID = 1000
OVERVIEW_TTL_S = 60

# Ort wie in TeslaMate: Geofence, sonst Name bzw. Straße + Ort
PLACE = """coalesce({g}.name, concat_ws(', ',
    coalesce({a}.name, nullif(concat_ws(' ', {a}.road, {a}.house_number), '')), {a}.city))"""

Q_CAR = """
select c.id, c.name, c.model, c.marketing_name, c.trim_badging, c.efficiency,
  (select version from updates u where u.car_id = c.id order by start_date desc limit 1) as firmware,
  (select max(end_km) from drives d where d.car_id = c.id) as odometer,
  (select min(start_date) from drives d where d.car_id = c.id) as since
from cars c order by c.display_priority nulls last, c.id limit 1
"""

# Offene Fahrten/Ladungen nur, wenn sie frisch sind: TeslaMate lässt nach Abstürzen
# gelegentlich eine ohne Ende zurück
Q_STATE = """
select s.state::text as state, s.start_date,
  (select start_date from drives where car_id = $1 and end_date is null
     and start_date > now() - interval '12 hours' order by start_date desc limit 1) as driving,
  (select start_date from charging_processes where car_id = $1 and end_date is null
     and start_date > now() - interval '24 hours' order by start_date desc limit 1) as charging
from states s where s.car_id = $1 order by s.start_date desc limit 1
"""

Q_TOTALS = f"""
select count(*) as drives, coalesce(sum(distance), 0) as km,
  coalesce(sum(distance) filter (where start_date at time zone 'UTC' at time zone '{TZ}'
    >= date_trunc('year', now() at time zone '{TZ}')), 0) as km_year,
  coalesce(sum(distance) filter (where start_date at time zone 'UTC' at time zone '{TZ}'
    >= date_trunc('month', now() at time zone '{TZ}')), 0) as km_month,
  sum((start_rated_range_km - end_rated_range_km) * $2) filter (
    where start_date > now() - interval '365 days') as kwh_year,
  sum(distance) filter (where start_date > now() - interval '365 days') as km_365
from drives where car_id = $1 and end_date is not null
"""

Q_CHARGE_TOTALS = """
select count(*) as count, coalesce(sum(cp.charge_energy_added), 0) as kwh,
  coalesce(sum(cp.charge_energy_added) filter (where dc.dc), 0) as kwh_dc,
  coalesce(sum(cp.charge_energy_used), 0) as kwh_used
from charging_processes cp
left join lateral (
  select bool_or(fast_charger_present) as dc from charges where charging_process_id = cp.id
) dc on true
where cp.car_id = $1 and cp.end_date is not null
"""

Q_MONTHS = f"""
with d as (
  select date_trunc('month', start_date at time zone 'UTC' at time zone '{TZ}') as m,
    count(*) as drives, sum(distance) as km, sum(duration_min) as minutes,
    sum((start_rated_range_km - end_rated_range_km) * $2) as kwh
  from drives where car_id = $1 and end_date is not null group by 1
), c as (
  select date_trunc('month', cp.start_date at time zone 'UTC' at time zone '{TZ}') as m,
    count(*) as charges,
    sum(cp.charge_energy_added) filter (where not coalesce(dc.dc, false)) as ac,
    sum(cp.charge_energy_added) filter (where dc.dc) as dc
  from charging_processes cp
  left join lateral (
    select bool_or(fast_charger_present) as dc from charges where charging_process_id = cp.id
  ) dc on true
  where cp.car_id = $1 and cp.end_date is not null group by 1
)
select to_char(coalesce(d.m, c.m), 'YYYY-MM') as month, d.drives, d.km, d.minutes, d.kwh,
  c.charges, c.ac, c.dc
from d full join c on c.m = d.m
order by 1 desc limit $3
"""

Q_DRIVES = f"""
select d.id, d.start_date, d.end_date, d.distance as km, d.duration_min as minutes,
  d.outside_temp_avg as temp, d.speed_max,
  (d.start_rated_range_km - d.end_rated_range_km) * $2 as kwh,
  {PLACE.format(g="gs", a="sa")} as start, {PLACE.format(g="ge", a="ea")} as end
from drives d
left join addresses sa on sa.id = d.start_address_id
left join addresses ea on ea.id = d.end_address_id
left join geofences gs on gs.id = d.start_geofence_id
left join geofences ge on ge.id = d.end_geofence_id
where d.car_id = $1 and d.end_date is not null
order by d.start_date desc limit $3
"""

Q_CHARGES = f"""
select cp.id, cp.start_date, cp.end_date, cp.duration_min as minutes,
  cp.charge_energy_added as kwh, cp.charge_energy_used as kwh_used,
  cp.start_battery_level as soc_start, cp.end_battery_level as soc_end,
  cp.outside_temp_avg as temp, x.dc, x.power_max,
  {PLACE.format(g="g", a="a")} as place
from charging_processes cp
left join addresses a on a.id = cp.address_id
left join geofences g on g.id = cp.geofence_id
left join lateral (
  select bool_or(fast_charger_present) as dc, max(charger_power) as power_max
  from charges where charging_process_id = cp.id
) x on true
where cp.car_id = $1 and cp.end_date is not null
order by cp.start_date desc limit $2
"""

# Verbrauch nach Außentemperatur in 5-K-Stufen; kurze Fahrten verzerren (Vorheizen, Rundung)
Q_TEMPS = """
select floor(outside_temp_avg / 5) * 5 as temp, count(*) as drives, sum(distance) as km,
  sum((start_rated_range_km - end_rated_range_km) * $2) as kwh
from drives
where car_id = $1 and end_date is not null and distance >= 5 and outside_temp_avg is not null
group by 1 order by 1
"""

# Hochgerechnete Reichweite bei 100 % je Monat, aus dem Ende der Ladungen (ab 40 %)
Q_BATTERY = f"""
select to_char(date_trunc('month', end_date at time zone 'UTC' at time zone '{TZ}'), 'YYYY-MM')
    as month,
  avg(end_rated_range_km / end_battery_level * 100) as range_full, count(*) as n
from charging_processes
where car_id = $1 and end_date is not null and end_battery_level >= 40
  and end_rated_range_km is not null
group by 1 order by 1
"""

Q_POSITION = """
select latitude, longitude, date from positions
where car_id = $1 and date > now() - interval '30 days' order by date desc limit 1
"""

Q_VISITED = f"""
select drive_id, la, lo from (
  select drive_id, round(latitude * {GRID})::int as la, round(longitude * {GRID})::int as lo,
    lag(round(latitude * {GRID})::int) over w as pla,
    lag(round(longitude * {GRID})::int) over w as plo
  from positions
  where drive_id in (select id from drives where car_id = $1 and start_date >= $2)
  window w as (partition by drive_id order by date)
) s
where la is distinct from pla or lo is distinct from plo
"""

Q_VISITED_STAMP = """
select count(*) as drives, coalesce(sum(distance), 0) as km, max(id) as last
from drives where car_id = $1 and start_date >= $2 and end_date is not null
"""


class TeslaMateError(Exception):
    """Datenbank nicht eingerichtet oder nicht erreichbar; Text ist für die Anzeige."""


def _f(v) -> float | None:
    return None if v is None else float(v)


def _ms(v: datetime | None) -> int | None:
    """UTC ohne Zone → Millisekunden seit 1970"""
    return None if v is None else int(v.replace(tzinfo=UTC).timestamp() * 1000)


def _wh_km(kwh, km) -> float | None:
    return float(kwh) * 1000 / float(km) if kwh is not None and km else None


def polylines(rows) -> list[list[int]]:
    """Gerasterte Punkte je Fahrt → Linien, jedes Wegstück nur einmal (oft gefahrene Straßen
    zählen sonst hundertfach). Jede Linie: [lat0, lng0, Δlat, Δlng, …] in 1/GRID Grad."""
    seen: set[tuple] = set()
    lines: list[list[int]] = []
    cur: list[int] | None = None
    prev = None
    drive = None
    for d, la, lo in rows:
        p = (la, lo)
        if d != drive:
            drive, prev, cur = d, None, None
        if prev is not None:
            edge = (prev, p) if prev < p else (p, prev)
            if edge in seen:
                cur = None
            else:
                seen.add(edge)
                if cur is None:
                    cur = [prev[0], prev[1]]
                    lines.append(cur)
                    last = prev
                cur += [la - last[0], lo - last[1]]
                last = p
        prev = p
    return lines


class TeslaMate:
    def __init__(self, dsn: str):
        self.dsn = dsn
        self._pool: asyncpg.Pool | None = None
        self._lock = asyncio.Lock()
        self._overview: tuple[float, dict] | None = None
        self._visited: dict[int, tuple[tuple, dict]] = {}

    @property
    def configured(self) -> bool:
        return bool(self.dsn)

    async def _db(self) -> asyncpg.Pool:
        if not self.dsn:
            raise TeslaMateError("TeslaMate ist nicht eingerichtet (TESLAMATE_DB_URL fehlt).")
        if self._pool is None:
            try:
                self._pool = await asyncpg.create_pool(
                    self.dsn,
                    min_size=0,
                    max_size=2,
                    timeout=5,
                    command_timeout=30,
                    # Zusätzlich zur Rolle: diese Verbindungen können nichts schreiben.
                    # Zeitzone UTC, damit Zeiten ohne Zone mit now() vergleichbar sind
                    server_settings={"default_transaction_read_only": "on", "timezone": "UTC"},
                )
            except (OSError, asyncpg.PostgresError) as exc:
                log.warning("TeslaMate-Datenbank nicht erreichbar: %s", exc)
                raise TeslaMateError("TeslaMate-Datenbank nicht erreichbar.") from exc
        return self._pool

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()

    async def _run(self, fn):
        pool = await self._db()
        try:
            async with pool.acquire() as con:
                return await fn(con)
        except (OSError, asyncpg.PostgresError, TimeoutError) as exc:
            log.warning("TeslaMate-Abfrage fehlgeschlagen: %s", exc)
            raise TeslaMateError("TeslaMate-Datenbank antwortet nicht.") from exc

    # ---- Überblick ---------------------------------------------------------------------------

    async def overview(self) -> dict:
        if self._overview and time.monotonic() - self._overview[0] < OVERVIEW_TTL_S:
            return self._overview[1]
        data = await self._run(self._load_overview)
        self._overview = (time.monotonic(), data)
        return data

    async def _load_overview(self, con: asyncpg.Connection) -> dict:
        car = await con.fetchrow(Q_CAR)
        if car is None:
            raise TeslaMateError("In TeslaMate ist noch kein Auto angelegt.")
        cid, eff = car["id"], car["efficiency"]
        state = await con.fetchrow(Q_STATE, cid)
        tot = await con.fetchrow(Q_TOTALS, cid, eff)
        ch = await con.fetchrow(Q_CHARGE_TOTALS, cid)
        months = await con.fetch(Q_MONTHS, cid, eff, 13)
        drives = await con.fetch(Q_DRIVES, cid, eff, 15)
        charges = await con.fetch(Q_CHARGES, cid, 12)
        temps = await con.fetch(Q_TEMPS, cid, eff)
        battery = await con.fetch(Q_BATTERY, cid)
        pos = await con.fetchrow(Q_POSITION, cid)

        if state is None:
            now = None
        elif state["driving"]:
            now = {"state": "driving", "since": _ms(state["driving"])}
        elif state["charging"]:
            now = {"state": "charging", "since": _ms(state["charging"])}
        else:
            now = {"state": state["state"], "since": _ms(state["start_date"])}

        return {
            "car": {
                "name": car["name"],
                "model": " ".join(filter(None, [f"Model {car['model']}", car["marketing_name"]])),
                "firmware": car["firmware"],
                "odometer": _f(car["odometer"]),
                "since": _ms(car["since"]),
            },
            "now": now,
            "position": (
                {"lat": _f(pos["latitude"]), "lng": _f(pos["longitude"]), "t": _ms(pos["date"])}
                if pos
                else None
            ),
            "totals": {
                "drives": tot["drives"],
                "km": _f(tot["km"]),
                "km_year": _f(tot["km_year"]),
                "km_month": _f(tot["km_month"]),
                "wh_km_year": _wh_km(tot["kwh_year"], tot["km_365"]),
                "charges": ch["count"],
                "kwh": _f(ch["kwh"]),
                "kwh_dc": _f(ch["kwh_dc"]),
                "kwh_used": _f(ch["kwh_used"]),
            },
            "months": [
                {
                    "month": r["month"],
                    "drives": r["drives"] or 0,
                    "km": _f(r["km"]) or 0,
                    "hours": (r["minutes"] or 0) / 60,
                    "wh_km": _wh_km(r["kwh"], r["km"]),
                    "charges": r["charges"] or 0,
                    "ac": _f(r["ac"]) or 0,
                    "dc": _f(r["dc"]) or 0,
                }
                for r in reversed(months)
            ],
            "drives": [
                {
                    "start": _ms(r["start_date"]),
                    "end": _ms(r["end_date"]),
                    "from": r["start"],
                    "to": r["end"],
                    "km": _f(r["km"]),
                    "minutes": r["minutes"],
                    "wh_km": _wh_km(r["kwh"], r["km"]),
                    "temp": _f(r["temp"]),
                    "speed_max": r["speed_max"],
                }
                for r in drives
            ],
            "charges": [
                {
                    "start": _ms(r["start_date"]),
                    "end": _ms(r["end_date"]),
                    "place": r["place"],
                    "kwh": _f(r["kwh"]),
                    "kwh_used": _f(r["kwh_used"]),
                    "soc_start": r["soc_start"],
                    "soc_end": r["soc_end"],
                    "minutes": r["minutes"],
                    "dc": bool(r["dc"]),
                    "power_max": r["power_max"],
                    "temp": _f(r["temp"]),
                }
                for r in charges
            ],
            "temps": [
                {
                    "temp": _f(r["temp"]),
                    "drives": r["drives"],
                    "km": _f(r["km"]),
                    "wh_km": _wh_km(r["kwh"], r["km"]),
                }
                for r in temps
            ],
            "battery": [
                {"month": r["month"], "range_full": _f(r["range_full"]), "n": r["n"]}
                for r in battery
            ],
        }

    # ---- Karte: wo das Auto schon überall war ------------------------------------------------

    async def visited(self, days: int | None) -> dict:
        """Gefahrene Strecken der letzten `days` Tage (None = alle). Die Rechnung dauert einige
        Sekunden; sie läuft erst wieder, wenn eine neue Fahrt dazukommt."""
        since = (
            datetime.now(UTC).replace(tzinfo=None) - timedelta(days=days)
            if days
            else datetime(2000, 1, 1)
        )
        key = days or 0

        async def load(con: asyncpg.Connection) -> dict:
            car = await con.fetchval("select id from cars order by display_priority nulls last, id")
            stamp = await con.fetchrow(Q_VISITED_STAMP, car, since)
            sig = (stamp["drives"], stamp["last"])
            hit = self._visited.get(key)
            if hit and hit[0] == sig:
                return hit[1]
            rows = await con.fetch(Q_VISITED, car, since)
            data = {
                "grid": GRID,
                "drives": stamp["drives"],
                "km": _f(stamp["km"]),
                "lines": polylines((r["drive_id"], r["la"], r["lo"]) for r in rows),
            }
            self._visited[key] = (sig, data)
            return data

        # Nacheinander: zwei gleichzeitige Erstaufrufe sollen nicht doppelt rechnen
        async with self._lock:
            return await self._run(load)
