"""Server: Proxmox (Knoten, Gäste, Speicher, Sicherungen) und Docker-Hosts (Container).

Proxmox mit einem API-Token, dem nur die Rolle PVEAuditor gehört; Docker über die Engine-API.
Abgefragt wird ausschließlich mit GET.
"""

from __future__ import annotations

import asyncio
import re
import time
from datetime import UTC, datetime
from urllib.parse import quote

import httpx

from homedash.hostsensors import HostSensors
from homedash.lan import Cached, SourceError, client, get_json, log, missing, num

# Sicherungen älter als das gelten als überfällig
BACKUP_STALE_S = 8 * 86400
BACKUP_TASKS = 15
# so viele Sicherungsläufe je Knoten werden nach gesicherten Gästen durchsucht
BACKUP_TASKS_SCAN = 60

_FINISHED = re.compile(r"Finished Backup of VM (\d+)")
_PBS_ARCHIVE = re.compile(r"archive '(?:vm|ct)/(\d+)/(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)'")


def _ms(sec) -> int | None:
    return int(sec * 1000) if sec else None


def _pct(used, total) -> float | None:
    return used / total * 100 if used is not None and total else None


# ---- Proxmox --------------------------------------------------------------------------------


class Proxmox:
    def __init__(self, url: str, token: str, verify: bool = False):
        self.configured = bool(url and token)
        self._url = url
        self._token = token
        self._verify = verify
        self._c: httpx.AsyncClient | None = None
        self.cache = Cached(self._load)
        # Gesicherte Gäste je abgeschlossenem Lauf (UPID); ein fertiges Protokoll ändert sich nicht
        self._task_logs: dict[str, dict[int, float]] = {}

    async def close(self) -> None:
        if self._c is not None:
            await self._c.aclose()

    async def snapshot(self) -> dict:
        if not self.configured:
            return missing("PROXMOX_URL", "PROXMOX_TOKEN")
        return await self.cache.get()

    async def _get(self, path: str, **params):
        if self._c is None:
            self._c = client(
                self._url,
                self._verify,
                headers={"Authorization": f"PVEAPIToken={self._token}"},
            )
        body = await get_json(self._c, "Proxmox", f"/api2/json{path}", params=params)
        return body.get("data") if isinstance(body, dict) else None

    async def _opt(self, path: str, **params):
        """Wie _get, aber fehlende Rechte o. Ä. lassen nur diesen Teil leer."""
        try:
            return await self._get(path, **params)
        except SourceError:
            return None

    async def _load(self) -> dict:
        res = await self._get("/cluster/resources") or []
        nodes = [r for r in res if r.get("type") == "node"]
        guests = [r for r in res if r.get("type") in ("qemu", "lxc") and not r.get("template")]
        stores = [r for r in res if r.get("type") == "storage"]
        online = [n["node"] for n in nodes if n.get("status") == "online"]

        status, rrd, updates, disks, tasks = await asyncio.gather(
            asyncio.gather(*(self._opt(f"/nodes/{n}/status") for n in online)),
            asyncio.gather(
                *(self._opt(f"/nodes/{n}/rrddata", timeframe="day", cf="AVERAGE") for n in online)
            ),
            asyncio.gather(*(self._opt(f"/nodes/{n}/apt/update") for n in online)),
            asyncio.gather(*(self._opt(f"/nodes/{n}/disks/list") for n in online)),
            asyncio.gather(
                *(
                    self._opt(f"/nodes/{n}/tasks", typefilter="vzdump", limit=BACKUP_TASKS_SCAN)
                    for n in online
                )
            ),
        )
        jobs = await self._opt("/cluster/backup") or []
        last = await self._last_backups(stores)
        for vmid, ctime in (await self._backups_from_tasks(tasks)).items():
            if vmid not in last or ctime > last[vmid][0]:
                last[vmid] = (ctime, None)

        by_node = {n: i for i, n in enumerate(online)}
        out_nodes = []
        for n in nodes:
            i = by_node.get(n["node"])
            st = (status[i] if i is not None else None) or {}
            mem = st.get("memory") or {}
            root = st.get("rootfs") or {}
            out_nodes.append(
                {
                    "name": n["node"],
                    "online": n.get("status") == "online",
                    "uptime": n.get("uptime"),
                    "cpu": (n.get("cpu") or 0) * 100,
                    "cpus": n.get("maxcpu"),
                    "cpu_model": (st.get("cpuinfo") or {}).get("model"),
                    "mem": mem.get("used", n.get("mem")),
                    "mem_total": mem.get("total", n.get("maxmem")),
                    "root": root.get("used"),
                    "root_total": root.get("total"),
                    "load": [num(x) for x in st.get("loadavg") or []],
                    "version": st.get("pveversion"),
                    "kernel": (st.get("current-kernel") or {}).get("release") or st.get("kversion"),
                    "updates": len(updates[i])
                    if i is not None and updates[i] is not None
                    else None,
                    "disks": [
                        {
                            "dev": d.get("devpath"),
                            "model": d.get("model"),
                            "size": d.get("size"),
                            "type": d.get("type"),
                            "health": d.get("health"),
                            # Proxmox meldet die verbleibende Lebensdauer in Prozent
                            "wearout": num(d.get("wearout")),
                        }
                        for d in ((disks[i] if i is not None else None) or [])
                        if not d.get("parent")
                    ],
                    "history": [
                        {
                            "t": _ms(p["time"]),
                            "cpu": (p.get("cpu") or 0) * 100,
                            "mem": _pct(p.get("memused"), p.get("memtotal")),
                        }
                        for p in ((rrd[i] if i is not None else None) or [])
                        if p.get("time") and p.get("cpu") is not None
                    ],
                }
            )

        now = time.time()
        out_guests = []
        for g in sorted(guests, key=lambda g: g.get("vmid", 0)):
            b = last.get(g.get("vmid"))
            out_guests.append(
                {
                    "vmid": g.get("vmid"),
                    "name": g.get("name") or str(g.get("vmid")),
                    "type": g.get("type"),
                    "node": g.get("node"),
                    "running": g.get("status") == "running",
                    "uptime": g.get("uptime"),
                    "cpu": (g.get("cpu") or 0) * 100,
                    "cpus": g.get("maxcpu"),
                    "mem": g.get("mem"),
                    "mem_total": g.get("maxmem"),
                    # VMs melden die Belegung nur mit Gast-Agent; dann 0
                    "disk": g.get("disk") or None,
                    "disk_total": g.get("maxdisk"),
                    "backup": _ms(b[0]) if b else None,
                    "backup_size": b[1] if b else None,
                    "backup_stale": not b or now - b[0] > BACKUP_STALE_S,
                }
            )

        seen = set()
        out_stores = []
        for s in stores:
            # Geteilter Speicher steht je Knoten einmal in der Liste
            key = s.get("storage") if s.get("shared") else (s.get("node"), s.get("storage"))
            if key in seen or s.get("status") != "available":
                continue
            seen.add(key)
            out_stores.append(
                {
                    "name": s.get("storage"),
                    "node": None if s.get("shared") else s.get("node"),
                    "type": s.get("plugintype"),
                    "content": s.get("content"),
                    "used": s.get("disk"),
                    "total": s.get("maxdisk"),
                }
            )

        runs = sorted(
            (t for ts in tasks for t in ts or []),
            key=lambda t: t.get("starttime") or 0,
            reverse=True,
        )[:BACKUP_TASKS]
        return {
            "nodes": out_nodes,
            "guests": out_guests,
            "storage": sorted(out_stores, key=lambda s: s["name"] or ""),
            "backups": {
                "jobs": [
                    {
                        "id": j.get("id"),
                        "enabled": j.get("enabled", 1) not in (0, "0", False),
                        "schedule": j.get("schedule") or j.get("starttime"),
                        "storage": j.get("storage"),
                        "guests": "alle" if j.get("all") else j.get("vmid"),
                        "mode": j.get("mode"),
                        "next": _ms(j.get("next-run")),
                    }
                    for j in jobs
                ],
                "runs": [
                    {
                        "start": _ms(t.get("starttime")),
                        "end": _ms(t.get("endtime")),
                        "node": t.get("node"),
                        "vmid": t.get("id") or None,
                        "ok": t.get("status") == "OK",
                        "running": "endtime" not in t,
                        "status": t.get("status"),
                    }
                    for t in runs
                ],
            },
        }

    async def _last_backups(self, stores: list[dict]) -> dict[int, tuple[float, int | None]]:
        """Jüngste Sicherung (Zeit, Größe) je Gast aus allen Speichern mit Inhalt „backup“"""
        queries, seen = [], set()
        for s in stores:
            if "backup" not in (s.get("content") or "") or s.get("status") != "available":
                continue
            key = s.get("storage") if s.get("shared") else (s.get("node"), s.get("storage"))
            if key in seen:
                continue
            seen.add(key)
            queries.append(
                self._opt(f"/nodes/{s['node']}/storage/{s['storage']}/content", content="backup")
            )
        last: dict[int, tuple[float, int | None]] = {}
        for items in await asyncio.gather(*queries):
            for it in items or []:
                vmid, ctime = it.get("vmid"), it.get("ctime")
                if vmid is None or not ctime:
                    continue
                vmid = int(vmid)
                if vmid not in last or ctime > last[vmid][0]:
                    last[vmid] = (ctime, it.get("size") or 0)
        return last

    async def _backups_from_tasks(self, tasks: list) -> dict[int, float]:
        """Jüngste erfolgreiche Sicherung je Gast aus den Protokollen der vzdump-Läufe.

        Den Speicherinhalt („content=backup“) zeigt Proxmox nur mit Datastore.AllocateSpace und
        VM.Backup – Rechte, mit denen man Sicherungen auch löschen kann. Die Protokolle reichen
        mit Sys.Audit, das der Auditor-Token hat.
        """
        done = [t for ts in tasks for t in ts or [] if t.get("upid") and "endtime" in t]
        new = [t for t in done if t["upid"] not in self._task_logs]
        logs = await asyncio.gather(
            *(
                self._opt(f"/nodes/{t['node']}/tasks/{quote(t['upid'], safe='')}/log", limit=50000)
                for t in new
            )
        )
        for t, lines in zip(new, logs, strict=True):
            if lines is not None:
                self._task_logs[t["upid"]] = parse_vzdump_log(lines, t.get("starttime"))
        keep = {t["upid"] for t in done}
        self._task_logs = {u: v for u, v in self._task_logs.items() if u in keep}

        last: dict[int, float] = {}
        for found in self._task_logs.values():
            for vmid, ctime in found.items():
                if ctime > last.get(vmid, 0):
                    last[vmid] = ctime
        return last


def parse_vzdump_log(lines: list, start: float | None) -> dict[int, float]:
    """Gäste mit „Finished Backup of VM …“ → Zeitpunkt (Archivname bei PBS, sonst Laufbeginn)"""
    stamps: dict[int, float] = {}
    out: dict[int, float] = {}
    for line in lines:
        text = (line.get("t") or "") if isinstance(line, dict) else ""
        if m := _PBS_ARCHIVE.search(text):
            dt = datetime.strptime(m[2], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
            stamps[int(m[1])] = dt.timestamp()
        elif m := _FINISHED.search(text):
            vmid = int(m[1])
            if ctime := stamps.get(vmid) or start:
                out[vmid] = ctime
    return out


# ---- Docker ---------------------------------------------------------------------------------


def parse_hosts(raw: str) -> list[tuple[str, str]]:
    """„name=http://host:2375, …“ → [(name, url)]; ohne Namen zählt der Host"""
    out = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        name, sep, url = part.partition("=")
        if not sep:
            url = name
            name = httpx.URL(url).host or url
        out.append((name.strip(), url.strip()))
    return out


def _iso_ms(v: str | None) -> int | None:
    # Docker: „2026-10-20T08:01:02.123456789Z“, nie gestartet: „0001-01-01T00:00:00Z“
    if not v or v.startswith("0001"):
        return None
    try:
        return int(datetime.fromisoformat(v).timestamp() * 1000)
    except ValueError:
        return None


def cpu_percent(stats: dict) -> float | None:
    cpu, pre = stats.get("cpu_stats") or {}, stats.get("precpu_stats") or {}
    try:
        d_cpu = cpu["cpu_usage"]["total_usage"] - pre["cpu_usage"]["total_usage"]
        d_sys = cpu["system_cpu_usage"] - pre["system_cpu_usage"]
    except (KeyError, TypeError):
        return None
    cpus = cpu.get("online_cpus") or len(cpu["cpu_usage"].get("percpu_usage") or []) or 1
    return d_cpu / d_sys * cpus * 100 if d_sys > 0 and d_cpu >= 0 else None


def mem_used(stats: dict) -> int | None:
    m = stats.get("memory_stats") or {}
    if "usage" not in m:
        return None
    # Wie „docker stats“: Seitencache zählt nicht (cgroup v2: inactive_file, v1: total_inactive_file)
    s = m.get("stats") or {}
    return m["usage"] - s.get("inactive_file", s.get("total_inactive_file", 0))


class DockerHost:
    def __init__(self, name: str, url: str):
        self.name = name
        self._c = httpx.AsyncClient(base_url=url.rstrip("/"), timeout=10)
        self.cache = Cached(self._load)

    async def close(self) -> None:
        await self._c.aclose()

    async def _get(self, path: str, **params):
        return await get_json(self._c, f"Docker {self.name}", path, params=params)

    async def _container(self, c: dict) -> dict:
        cid = c["Id"]
        try:
            # Ohne one-shot wartet Docker eine Messung ab: nur so gibt es eine CPU-Last
            info, stats = await asyncio.gather(
                self._get(f"/containers/{cid}/json"),
                self._get(f"/containers/{cid}/stats", stream="false")
                if c.get("State") == "running"
                else asyncio.sleep(0, {}),
            )
        except SourceError as exc:
            log.info("Docker %s: Container %s ohne Details: %s", self.name, cid[:12], exc)
            info, stats = {}, {}
        state = info.get("State") or {}
        labels = c.get("Labels") or {}
        return {
            "name": (c.get("Names") or ["?"])[0].lstrip("/"),
            "image": c.get("Image"),
            "project": labels.get("com.docker.compose.project"),
            "state": c.get("State"),
            # Gestoppte Container behalten den letzten Befund, der zählt dann nicht
            "health": (state.get("Health") or {}).get("Status") if state.get("Running") else None,
            "started": _iso_ms(state.get("StartedAt")) if c.get("State") == "running" else None,
            "finished": _iso_ms(state.get("FinishedAt")),
            "exit_code": state.get("ExitCode"),
            "restarts": info.get("RestartCount"),
            "cpu": cpu_percent(stats),
            "mem": mem_used(stats),
            "mem_limit": (stats.get("memory_stats") or {}).get("limit"),
        }

    async def _load(self) -> dict:
        info, containers = await asyncio.gather(
            self._get("/info"), self._get("/containers/json", all="true")
        )
        items = await asyncio.gather(*(self._container(c) for c in containers))
        return {
            "name": self.name,
            "host": info.get("Name"),
            "version": info.get("ServerVersion"),
            "os": info.get("OperatingSystem"),
            "cpus": info.get("NCPU"),
            "mem_total": info.get("MemTotal"),
            "running": info.get("ContainersRunning"),
            "total": info.get("Containers"),
            "images": info.get("Images"),
            "containers": sorted(items, key=lambda c: (c["state"] != "running", c["name"])),
        }

    async def snapshot(self) -> dict:
        data = await self.cache.get()
        return data if "error" not in data else {"name": self.name, **data}


class Server:
    def __init__(
        self, proxmox: Proxmox, docker: list[DockerHost], sensors: HostSensors | None = None
    ):
        self.proxmox = proxmox
        self.docker = docker
        self.sensors = sensors

    async def snapshot(self) -> dict:
        pve, *docker = await asyncio.gather(
            self.proxmox.snapshot(), *(d.snapshot() for d in self.docker)
        )
        # Das LXC sieht die Sensoren seines Hosts; ohne Cluster ist das der einzige Knoten.
        # Zwischengespeicherte Proxmox-Daten nicht verändern: Knoten kopieren
        if self.sensors and len(pve.get("nodes") or []) == 1:
            sensors = await self.sensors.snapshot()
            pve = {**pve, "nodes": [{**pve["nodes"][0], "sensors": sensors}]}
        return {
            "proxmox": pve,
            "docker": docker if self.docker else missing("DOCKER_HOSTS"),
        }

    async def close(self) -> None:
        await asyncio.gather(
            self.proxmox.close(),
            *(d.close() for d in self.docker),
        )
