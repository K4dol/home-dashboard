import time

import httpx

from homedash.network import OPNsense, PiHole, UniFi, merge_devices, uptime_s
from homedash.server import (
    DockerHost,
    Proxmox,
    cpu_percent,
    mem_used,
    parse_hosts,
    parse_vzdump_log,
)


def mock(routes: dict, seen: list | None = None, base="https://x.invalid"):
    """Antworten je Pfad; was fehlt, ist 404. `seen` sammelt Methode und Pfad."""

    def handler(req: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append((req.method, req.url.path, dict(req.headers)))
        body = routes.get(req.url.path)
        if callable(body):
            return body(req)
        if body is None:
            return httpx.Response(404)
        return httpx.Response(200, json=body)

    return httpx.AsyncClient(base_url=base, transport=httpx.MockTransport(handler))


NOW = int(time.time())
UPID = "UPID:pve:0010E744:0043FD76:6AFAB664:vzdump::root@pam:"

PVE = {
    "/api2/json/cluster/resources": {
        "data": [
            {"type": "node", "node": "pve", "status": "online", "cpu": 0.12, "maxcpu": 8},
            {
                "type": "lxc",
                "vmid": 119,
                "name": "ha-dashboard",
                "node": "pve",
                "status": "running",
                "uptime": 3600,
                "cpu": 0.01,
                "mem": 1,
                "maxmem": 2,
            },
            {
                "type": "qemu",
                "vmid": 100,
                "name": "haos",
                "node": "pve",
                "status": "running",
                "disk": 0,
                "maxdisk": 32,
            },
            {"type": "lxc", "vmid": 105, "name": "pihole", "node": "pve", "status": "running"},
            {"type": "qemu", "vmid": 9000, "name": "vorlage", "node": "pve", "template": 1},
            {
                "type": "storage",
                "storage": "nas",
                "node": "pve",
                "shared": 1,
                "status": "available",
                "content": "backup,iso",
                "disk": 5,
                "maxdisk": 10,
            },
        ]
    },
    "/api2/json/nodes/pve/status": {
        "data": {
            "uptime": 99,
            "loadavg": ["0.50", "0.40", "0.30"],
            "memory": {"used": 4, "total": 16},
            "pveversion": "pve-manager/9.0.3",
        }
    },
    "/api2/json/nodes/pve/rrddata": {
        "data": [{"time": 1000, "cpu": 0.25, "memused": 1, "memtotal": 4}, {"time": 1060}]
    },
    "/api2/json/nodes/pve/apt/update": {"data": [{"Package": "a"}, {"Package": "b"}]},
    "/api2/json/nodes/pve/storage/nas/content": {
        "data": [
            {"vmid": 119, "ctime": NOW - 3600, "size": 7},
            {"vmid": 119, "ctime": NOW - 90000, "size": 6},
            {"vmid": 100, "ctime": NOW - 30 * 86400, "size": 9},
        ]
    },
    "/api2/json/nodes/pve/tasks": {
        "data": [
            {
                "starttime": NOW - 7200,
                "endtime": NOW - 7000,
                "status": "OK",
                "node": "pve",
                "upid": UPID,
            },
            {"starttime": NOW - 600, "status": "", "node": "pve"},
        ]
    },
    "/api2/json/cluster/backup": {"data": [{"id": "täglich", "schedule": "02:00", "all": 1}]},
    # Die Speicherliste kennt 105 nicht (fehlende Rechte), das Protokoll schon
    f"/api2/json/nodes/pve/tasks/{UPID}/log": {
        "data": [
            {"n": 1, "t": "INFO: Starting Backup of VM 105 (lxc)"},
            {"n": 2, "t": "INFO: Finished Backup of VM 105 (00:00:09)"},
            {"n": 3, "t": "ERROR: Backup of VM 100 failed - kaputt"},
        ]
    },
}


async def test_proxmox_overview():
    seen = []
    pve = Proxmox("https://pve.invalid:8006", "dash@pve!ro=geheim")
    pve._c = mock(PVE, seen)
    data = await pve.snapshot()

    node = data["nodes"][0]
    assert node["cpu"] == 12 and node["load"] == [0.5, 0.4, 0.3] and node["updates"] == 2
    assert node["mem"] == 4 and node["history"] == [{"t": 1_000_000, "cpu": 25, "mem": 25}]
    # Disks ohne Recht: leer statt Fehler
    assert node["disks"] == []

    guests = {g["vmid"]: g for g in data["guests"]}
    assert set(guests) == {100, 105, 119}, "Vorlagen gehören nicht dazu"
    assert guests[119]["backup"] == (NOW - 3600) * 1000 and guests[119]["backup_size"] == 7
    assert not guests[119]["backup_stale"] and guests[100]["backup_stale"]
    assert guests[100]["disk"] is None
    assert guests[105]["backup"] == (NOW - 7200) * 1000 and not guests[105]["backup_stale"]

    assert data["storage"] == [
        {"name": "nas", "node": None, "type": None, "content": "backup,iso", "used": 5, "total": 10}
    ]
    runs = data["backups"]["runs"]
    assert runs[0]["running"] and runs[1]["ok"]
    assert data["backups"]["jobs"][0]["guests"] == "alle"
    assert {m for m, *_ in seen} == {"GET"}, "Proxmox wird nur gelesen"


def test_parse_vzdump_log():
    lines = [
        {"t": "INFO: Starting Backup of VM 100 (qemu)"},
        {"t": "INFO: creating Proxmox Backup Server archive 'vm/100/2026-11-16T07:53:08Z'"},
        {"t": "INFO: Finished Backup of VM 100 (00:03:34)"},
        {"t": "INFO: Starting Backup of VM 102 (lxc)"},
        {"t": "ERROR: Backup of VM 102 failed - Fehler"},
        {"t": "INFO: creating vzdump archive '/var/lib/vz/dump/vzdump-lxc-110-2026_11_16.tar'"},
        {"t": "INFO: Finished Backup of VM 110 (00:00:10)"},
    ]
    assert parse_vzdump_log(lines, 1000) == {100: 1794815588, 110: 1000}
    assert parse_vzdump_log([], 1000) == {}


async def test_proxmox_not_configured():
    assert await Proxmox("", "").snapshot() == {"missing": ["PROXMOX_URL", "PROXMOX_TOKEN"]}


async def test_proxmox_rejected_token_is_a_message():
    pve = Proxmox("https://pve.invalid:8006", "x")
    pve._c = mock({"/api2/json/cluster/resources": lambda _: httpx.Response(401)})
    assert "lehnt den Zugang ab" in (await pve.snapshot())["error"]


def test_parse_hosts():
    assert parse_hosts(" tm=http://198.51.100.8:2375, http://192.0.2.2:2375 ,") == [
        ("tm", "http://198.51.100.8:2375"),
        ("192.0.2.2", "http://192.0.2.2:2375"),
    ]


def test_docker_cpu_and_memory():
    stats = {
        "cpu_stats": {
            "cpu_usage": {"total_usage": 300},
            "system_cpu_usage": 2000,
            "online_cpus": 4,
        },
        "precpu_stats": {"cpu_usage": {"total_usage": 100}, "system_cpu_usage": 1000},
        "memory_stats": {"usage": 500, "stats": {"inactive_file": 100}, "limit": 1000},
    }
    assert cpu_percent(stats) == 80
    assert mem_used(stats) == 400
    assert cpu_percent({"cpu_stats": {}, "precpu_stats": {}}) is None


async def test_docker_host():
    seen = []
    d = DockerHost("tm", "http://docker.invalid:2375")
    d._c = mock(
        {
            "/info": {"ServerVersion": "28.5.1", "ContainersRunning": 1, "Containers": 2},
            "/containers/json": [
                {
                    "Id": "b" * 64,
                    "Names": ["/vaultwarden"],
                    "State": "running",
                    "Labels": {"com.docker.compose.project": "vw"},
                },
                {"Id": "a" * 64, "Names": ["/alt"], "State": "exited"},
            ],
            f"/containers/{'b' * 64}/json": {
                "State": {
                    "Running": True,
                    "StartedAt": "2026-10-20T08:00:00.123456789Z",
                    "Health": {"Status": "healthy"},
                },
                "RestartCount": 0,
            },
            f"/containers/{'b' * 64}/stats": {"memory_stats": {"usage": 10}},
            f"/containers/{'a' * 64}/json": {"State": {"ExitCode": 1}},
        },
        seen,
    )
    data = await d.snapshot()
    vw, alt = data["containers"]
    assert vw["name"] == "vaultwarden" and vw["project"] == "vw" and vw["health"] == "healthy"
    assert vw["started"] == 1792483200123 and vw["mem"] == 10
    assert alt["state"] == "exited" and alt["exit_code"] == 1 and alt["started"] is None
    assert not any(p.endswith(f"{'a' * 64}/stats") for _, p, _h in seen)
    assert {m for m, *_ in seen} == {"GET"}


async def test_pihole_logs_in_again_when_session_expired():
    logins = []

    def auth(req):
        logins.append(req.method)
        return httpx.Response(200, json={"session": {"valid": True, "sid": f"s{len(logins)}"}})

    def summary(req):
        if req.headers.get("X-FTL-SID") != "s2":
            return httpx.Response(401)
        return httpx.Response(200, json={"queries": {"total": 10, "blocked": 2}})

    ph = PiHole("https://pihole.invalid", "app-passwort")
    ph._c = mock({"/api/auth": auth, "/api/stats/summary": summary})
    ph._sid = None
    data = await ph.snapshot()
    assert data["queries"] == 10 and data["blocked"] == 2
    assert logins == ["POST", "POST"]


async def test_pihole_wrong_password():
    ph = PiHole("https://pihole.invalid", "falsch")
    ph._c = mock({"/api/auth": lambda _: httpx.Response(401, json={"session": {"valid": False}})})
    assert (await ph.snapshot()) == {"error": "Pi-hole lehnt das Passwort ab."}


async def test_opnsense_needs_key_and_secret():
    assert "missing" in await OPNsense("https://fw.invalid", "key", "").snapshot()


def test_merge_devices():
    opn = {
        "arp": [
            {
                "ip": "198.51.100.20",
                "mac": "aa:bb:cc:dd:ee:01",
                "hostname": None,
                "vendor": "Shelly",
                "net": "LAN",
            },
            {
                "ip": "203.0.113.5",
                "mac": "aa:bb:cc:dd:ee:02",
                "hostname": "kamera",
                "vendor": None,
                "net": "CAM",
            },
        ],
        "leases": [{"ip": "198.51.100.20", "mac": "aa:bb:cc:dd:ee:01", "hostname": "shelly-tv"}],
    }
    unifi = {
        "clients": [
            {
                "name": "Pixel",
                "ip": "198.51.100.3",
                "mac": "aa:bb:cc:dd:ee:03",
                "type": "wireless",
                "via": "AP Wohnzimmer",
                "since": 5,
            },
        ]
    }
    pihole = {
        "devices": [
            {
                "mac": "aa:bb:cc:dd:ee:03",
                "vendor": "Google",
                "queries": 99,
                "last_query": 7,
                "names": ["pixel.lan"],
                "ips": ["198.51.100.3"],
            },
            {
                "mac": "aa:bb:cc:dd:ee:09",
                "vendor": None,
                "queries": 1,
                "last_query": 1,
                "names": [],
                "ips": ["198.51.100.99"],
            },
        ]
    }
    devices = merge_devices(opn, unifi, pihole, "198.51.100.0/24")
    assert [d["ip"] for d in devices] == ["198.51.100.3", "198.51.100.20", "203.0.113.5"]
    pixel, shelly, cam = devices
    assert pixel["name"] == "Pixel" and pixel["vendor"] == "Google" and pixel["queries"] == 99
    assert pixel["via"] == "AP Wohnzimmer" and pixel["lan"]
    assert shelly["name"] == "shelly-tv" and shelly["net"] == "LAN"
    assert cam["name"] == "kamera" and not cam["lan"]


def test_merge_devices_from_pihole_only():
    recent = {
        "mac": "aa:bb:cc:dd:ee:01",
        "vendor": None,
        "queries": 3,
        "last_query": time.time() * 1000,
        "names": ["nas"],
        "ips": ["198.51.100.100"],
    }
    old = recent | {"mac": "aa:bb:cc:dd:ee:02", "last_query": 1}
    devices = merge_devices({}, {}, {"devices": [recent, old]}, "198.51.100.0/24")
    assert [d["name"] for d in devices] == ["nas"]


def test_opnsense_uptime():
    assert uptime_s("10 days, 05:13:22") == 10 * 86400 + 5 * 3600 + 13 * 60 + 22
    assert uptime_s("1 day, 00:01:00") == 86460
    assert uptime_s("05:13") == 5 * 3600 + 13 * 60
    assert uptime_s(None) is None


async def test_unifi_ignores_mac_as_name():
    base = "/proxy/network/integration/v1/sites"
    u = UniFi("https://unifi.invalid", "key")
    u._c = mock(
        {
            base: {"data": [{"id": "s1", "name": "Default"}], "totalCount": 1},
            f"{base}/s1/devices": {"data": [], "totalCount": 0},
            f"{base}/s1/clients": {
                "data": [
                    {
                        "name": "BC:24:11:E7:B7:63",
                        "macAddress": "bc:24:11:e7:b7:63",
                        "type": "WIRED",
                    },
                    {"name": "Pixel", "macAddress": "aa:bb:cc:dd:ee:03", "type": "WIRELESS"},
                ],
                "totalCount": 2,
            },
        }
    )
    clients = (await u.snapshot())["clients"]
    assert [c["name"] for c in clients] == [None, "Pixel"]
    assert [c["type"] for c in clients] == ["wired", "wireless"]
