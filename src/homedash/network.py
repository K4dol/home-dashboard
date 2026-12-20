"""Netzwerk: OPNsense (WAN, Schnittstellen, ARP), UniFi (Geräte, Clients), Pi-hole (DNS).

Alle drei nur lesend. Die Geräteliste führt ARP-Tabelle, UniFi-Clients, DHCP-Namen und
Pi-hole-Anfragen über die MAC-Adresse zusammen.
"""

from __future__ import annotations

import asyncio
import ipaddress
import re
import time
from datetime import datetime

import httpx

from homedash.lan import Cached, SourceError, client, get_json, log, missing, num

UNIFI_PAGE = 200
TOP = 8


def _mac(v) -> str | None:
    return (
        v.lower().replace("-", ":")
        if isinstance(v, str) and v.count(":") + v.count("-") == 5
        else None
    )


def _iso_ms(v) -> int | None:
    if not v:
        return None
    try:
        return int(datetime.fromisoformat(str(v)).timestamp() * 1000)
    except ValueError:
        return None


def uptime_s(v) -> int | None:
    """OPNsense: „10 days, 05:13:22“ bzw. „05:13:22“ → Sekunden"""
    m = re.match(r"\s*(?:(\d+) days?,\s*)?(\d+):(\d+)(?::(\d+))?", str(v or ""))
    if not m:
        return None
    d, h, mi, sec = (int(x or 0) for x in m.groups())
    return ((d * 24 + h) * 60 + mi) * 60 + sec


def _rows(body) -> list[dict]:
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        for key in ("rows", "items", "data"):
            if isinstance(body.get(key), list):
                return body[key]
    return []


# ---- OPNsense -------------------------------------------------------------------------------


class OPNsense:
    def __init__(self, url: str, key: str, secret: str, verify: bool = False):
        self.configured = bool(url and key and secret)
        self._c = client(url, verify, auth=(key, secret)) if self.configured else None
        self.cache = Cached(self._load)
        # Letzte Zählerstände der Schnittstellen, für Durchsatz in Bit/s
        self._traffic: tuple[float, dict] | None = None

    async def close(self) -> None:
        if self._c is not None:
            await self._c.aclose()

    async def snapshot(self) -> dict:
        if not self.configured:
            return missing("OPNSENSE_URL", "OPNSENSE_KEY", "OPNSENSE_SECRET")
        return await self.cache.get()

    async def _get(self, path: str):
        return await get_json(self._c, "OPNsense", f"/api{path}")

    async def _opt(self, *paths: str):
        """Erster Pfad, der antwortet – Endpunkte heißen je nach Version und Dienst anders."""
        for path in paths:
            try:
                return await self._get(path)
            except SourceError:
                continue
        return None

    async def _counters(self) -> tuple[float, dict]:
        body = await self._get("/diagnostics/traffic/interface")
        out = {}
        for key, it in (body.get("interfaces") or {}).items():
            out[key] = (num(it.get("bytes received")), num(it.get("bytes transmitted")))
        return time.monotonic(), out

    async def _rates(self) -> dict:
        prev = self._traffic
        if prev is None or time.monotonic() - prev[0] > 300:
            prev = await self._counters()
            await asyncio.sleep(1)
        cur = await self._counters()
        self._traffic = cur
        dt = cur[0] - prev[0]
        rates = {}
        for key, (rx, tx) in cur[1].items():
            p = prev[1].get(key)
            if not p or dt <= 0 or None in (rx, tx, *p) or rx < p[0] or tx < p[1]:
                continue
            rates[key] = ((rx - p[0]) * 8 / dt, (tx - p[1]) * 8 / dt)
        return rates

    async def _load(self) -> dict:
        # Pfade in snake_case: die Rechte von OPNsense (26.x) greifen nur auf diese Schreibweise.
        # Erst eine Abfrage allein: stimmt der Zugang nicht, kommt eine klare Meldung
        info = await self._get("/diagnostics/system/system_information")
        res = await asyncio.gather(
            self._opt("/diagnostics/system/system_time"),
            self._opt("/diagnostics/system/system_resources"),
            self._opt("/routes/gateway/status"),
            self._opt("/interfaces/overview/interfaces_info"),
            self._opt("/core/firmware/status"),
            self._opt("/diagnostics/interface/get_arp"),
            self._opt(
                "/dnsmasq/leases/search", "/kea/leases4/search", "/dhcpv4/leases/search_lease"
            ),
            self._rates(),
            return_exceptions=True,
        )
        clock, resources, gateways, ifaces, firmware, arp, leases, rates = (
            None if isinstance(r, BaseException) else r for r in res
        )
        clock, resources, firmware = clock or {}, resources or {}, firmware or {}
        rates = rates or {}
        mem = resources.get("memory") or {}

        interfaces = []
        for it in _rows(ifaces):
            if not it.get("enabled", True) or it.get("identifier") in (None, "", "lo0"):
                continue
            rate = rates.get(it["identifier"])
            interfaces.append(
                {
                    "id": it["identifier"],
                    "name": it.get("description") or it["identifier"],
                    "device": it.get("device"),
                    "up": it.get("status") == "up",
                    "ip": it.get("addr4") or None,
                    "rx": rate[0] if rate else None,
                    "tx": rate[1] if rate else None,
                }
            )

        upgrades = firmware.get("upgrade_packages")
        product = firmware.get("product") or {}
        return {
            "name": info.get("name"),
            "versions": info.get("versions") or [],
            "uptime": uptime_s(clock.get("uptime")),
            "load": [num(x) for x in str(clock.get("loadavg") or "").split(",") if x.strip()],
            "mem": num(mem.get("used")),
            "mem_total": num(mem.get("total")),
            "version": firmware.get("product_version") or product.get("product_version"),
            "updates": len(upgrades)
            if isinstance(upgrades, list)
            else num(firmware.get("updates")),
            "update_status": firmware.get("status_msg"),
            "gateways": [
                {
                    "name": g.get("name"),
                    "address": g.get("address"),
                    "status": g.get("status_translated") or g.get("status"),
                    "ok": g.get("status") in ("none", "online", None),
                    "rtt": num(g.get("delay")),
                    "loss": num(g.get("loss")),
                }
                for g in _rows(gateways)
            ],
            "interfaces": interfaces,
            "arp": [
                {
                    "ip": a.get("ip"),
                    "mac": _mac(a.get("mac")),
                    "hostname": a.get("hostname") or None,
                    "vendor": a.get("manufacturer") or None,
                    "net": a.get("intf_description") or a.get("intf"),
                }
                for a in _rows(arp)
                if not a.get("expired") and _mac(a.get("mac"))
            ],
            "leases": [
                {
                    "ip": le.get("address"),
                    "mac": _mac(le.get("hwaddr") or le.get("mac")),
                    "hostname": le.get("hostname") or le.get("descr") or None,
                }
                for le in _rows(leases)
                if _mac(le.get("hwaddr") or le.get("mac"))
            ],
        }


# ---- UniFi (Network-Integration-API mit API-Schlüssel) --------------------------------------


class UniFi:
    def __init__(self, url: str, key: str, site: str = "", verify: bool = False):
        self.configured = bool(url and key)
        self._site = site
        self._c = (
            client(url, verify, headers={"X-API-KEY": key, "Accept": "application/json"})
            if self.configured
            else None
        )
        self.cache = Cached(self._load)

    async def close(self) -> None:
        if self._c is not None:
            await self._c.aclose()

    async def snapshot(self) -> dict:
        if not self.configured:
            return missing("UNIFI_URL", "UNIFI_KEY")
        return await self.cache.get()

    async def _get(self, path: str, **params):
        return await get_json(
            self._c, "UniFi", f"/proxy/network/integration/v1{path}", params=params
        )

    async def _all(self, path: str) -> list[dict]:
        out: list[dict] = []
        while True:
            body = await self._get(path, offset=len(out), limit=UNIFI_PAGE)
            page = _rows(body)
            out += page
            if not page or len(out) >= (body.get("totalCount") or 0) or len(out) > 2000:
                return out

    async def _device(self, site: str, d: dict) -> dict:
        try:
            detail, stats = await asyncio.gather(
                self._get(f"/sites/{site}/devices/{d['id']}"),
                self._get(f"/sites/{site}/devices/{d['id']}/statistics/latest"),
            )
        except SourceError:
            detail, stats = {}, {}
        up = stats.get("uplink") or {}
        return {
            "id": d["id"],
            "name": d.get("name"),
            "model": d.get("model"),
            "mac": _mac(d.get("macAddress")),
            "ip": d.get("ipAddress"),
            "online": d.get("state") == "ONLINE",
            "state": d.get("state"),
            "features": d.get("features") or [],
            "firmware": detail.get("firmwareVersion"),
            "update": bool(detail.get("firmwareUpdatable")),
            "uptime": stats.get("uptimeSec"),
            "cpu": stats.get("cpuUtilizationPct"),
            "mem": stats.get("memoryUtilizationPct"),
            "tx": up.get("txRateBps"),
            "rx": up.get("rxRateBps"),
        }

    async def _load(self) -> dict:
        sites = _rows(await self._get("/sites"))
        if not sites:
            raise SourceError("UniFi meldet keinen Standort.")
        site = next(
            (
                s
                for s in sites
                if self._site in (s.get("name"), s.get("internalReference"), s["id"])
            ),
            sites[0],
        )
        sid = site["id"]
        devices, clients = await asyncio.gather(
            self._all(f"/sites/{sid}/devices"), self._all(f"/sites/{sid}/clients")
        )
        out_devices = await asyncio.gather(*(self._device(sid, d) for d in devices))
        names = {d["id"]: d.get("name") for d in devices}

        def name(c):
            # Ohne vergebenen Namen meldet UniFi die MAC-Adresse als Namen
            n = c.get("name")
            return None if not n or _mac(n) == _mac(c.get("macAddress")) else n

        return {
            "site": site.get("name"),
            "devices": sorted(out_devices, key=lambda d: d["name"] or ""),
            "clients": [
                {
                    "name": name(c),
                    "ip": c.get("ipAddress"),
                    "mac": _mac(c.get("macAddress")),
                    "type": (c.get("type") or "").lower() or None,
                    "via": names.get(c.get("uplinkDeviceId")),
                    "since": _iso_ms(c.get("connectedAt")),
                }
                for c in clients
            ],
        }


# ---- Pi-hole v6 -----------------------------------------------------------------------------


class PiHole:
    def __init__(self, url: str, password: str, verify: bool = False):
        self.configured = bool(url)
        self._password = password
        self._c = client(url, verify) if self.configured else None
        self._sid: str | None = None
        self.cache = Cached(self._load)

    async def close(self) -> None:
        if self._c is None:
            return
        if self._sid:
            # Pi-hole hat nur wenige Sitzungen frei: die eigene abmelden
            try:
                await self._c.delete("/api/auth", headers={"X-FTL-SID": self._sid})
            except httpx.HTTPError:
                pass
        await self._c.aclose()

    async def snapshot(self) -> dict:
        if not self.configured:
            return missing("PIHOLE_URL", "PIHOLE_PASSWORD")
        return await self.cache.get()

    async def _login(self) -> None:
        try:
            r = await self._c.post("/api/auth", json={"password": self._password})
        except httpx.HTTPError as exc:
            log.warning("Pi-hole nicht erreichbar: %s", type(exc).__name__)
            raise SourceError("Pi-hole nicht erreichbar.") from exc
        try:
            session = r.json().get("session") or {}
        except ValueError:
            session = {}
        if r.status_code >= 400 or not session.get("valid"):
            raise SourceError("Pi-hole lehnt das Passwort ab.")
        # Ohne Passwort im Pi-hole gibt es keine Sitzung, dann geht es auch so
        self._sid = session.get("sid") or ""

    async def _get(self, path: str, **params):
        for attempt in range(2):
            if self._sid is None:
                await self._login()
            headers = {"X-FTL-SID": self._sid} if self._sid else {}
            try:
                return await get_json(
                    self._c, "Pi-hole", f"/api{path}", params=params, headers=headers
                )
            except SourceError as exc:
                # Sitzung abgelaufen: einmal neu anmelden
                if "Zugang" in str(exc) and attempt == 0:
                    self._sid = None
                    continue
                raise
        raise SourceError("Pi-hole lehnt den Zugang ab.")

    async def _opt(self, path: str, **params):
        try:
            return await self._get(path, **params)
        except SourceError:
            return None

    async def _load(self) -> dict:
        summary = await self._get("/stats/summary")
        blocking, history, blocked, clients, upstreams, version, devices = await asyncio.gather(
            self._opt("/dns/blocking"),
            self._opt("/history"),
            self._opt("/stats/top_domains", blocked="true", count=TOP),
            self._opt("/stats/top_clients", count=TOP),
            self._opt("/stats/upstreams"),
            self._opt("/info/version"),
            self._opt("/network/devices", max_devices=500, max_addresses=4),
        )
        q = summary.get("queries") or {}
        grav = summary.get("gravity") or {}
        ver = (version or {}).get("version") or {}
        updates = [
            name
            for name in ("core", "web", "ftl")
            if (v := ver.get(name) or {}).get("local", {}).get("version")
            and v.get("remote", {}).get("version")
            and v["local"]["version"] != v["remote"]["version"]
        ]
        return {
            "blocking": (blocking or {}).get("blocking"),
            "queries": q.get("total"),
            "blocked": q.get("blocked"),
            "blocked_pct": q.get("percent_blocked"),
            "cached": q.get("cached"),
            "forwarded": q.get("forwarded"),
            "domains": q.get("unique_domains"),
            "clients": (summary.get("clients") or {}).get("active"),
            "gravity": grav.get("domains_being_blocked"),
            "gravity_updated": (grav.get("last_update") or 0) * 1000 or None,
            "version": ((ver.get("core") or {}).get("local") or {}).get("version"),
            "updates": updates,
            "history": [
                {
                    "t": int(h["timestamp"] * 1000),
                    "total": h.get("total"),
                    "blocked": h.get("blocked"),
                }
                for h in (history or {}).get("history") or []
                if h.get("timestamp")
            ],
            "top_blocked": [
                {"domain": d.get("domain"), "count": d.get("count")}
                for d in (blocked or {}).get("domains") or []
            ],
            "top_clients": [
                {"ip": c.get("ip"), "name": c.get("name") or None, "count": c.get("count")}
                for c in (clients or {}).get("clients") or []
            ],
            "upstreams": [
                {
                    "name": u.get("name") or u.get("ip"),
                    "count": u.get("count"),
                    "ms": num((u.get("statistics") or {}).get("response")),
                }
                for u in (upstreams or {}).get("upstreams") or []
                if u.get("count")
            ],
            "devices": [
                {
                    "mac": _mac(d.get("hwaddr")),
                    "vendor": d.get("macVendor") or None,
                    "queries": d.get("numQueries"),
                    "last_query": (d.get("lastQuery") or 0) * 1000 or None,
                    "names": [ip.get("name") for ip in d.get("ips") or [] if ip.get("name")],
                    "ips": [ip.get("ip") for ip in d.get("ips") or [] if ip.get("ip")],
                }
                for d in (devices or {}).get("devices") or []
                if _mac(d.get("hwaddr"))
            ],
        }


# ---- Geräteliste ----------------------------------------------------------------------------


def _subnet(net: str):
    try:
        return ipaddress.ip_network(net, strict=False)
    except ValueError:
        return None


def _in(ip, net) -> bool:
    try:
        return net is not None and ipaddress.ip_address(ip) in net
    except (TypeError, ValueError):
        return False


def merge_devices(opn: dict, unifi: dict, pihole: dict, lan: str) -> list[dict]:
    """Ein Eintrag je MAC: ARP (OPNsense) und UniFi-Clients sind „gerade da“, DHCP und Pi-hole
    ergänzen nur Namen, Hersteller und DNS-Anfragen."""
    net = _subnet(lan)
    out: dict[str, dict] = {}

    def entry(mac: str) -> dict:
        return out.setdefault(
            mac,
            {
                "mac": mac,
                "ip": None,
                "name": None,
                "vendor": None,
                "net": None,
                "type": None,
                "via": None,
                "since": None,
                "queries": None,
                "last_query": None,
            },
        )

    for a in opn.get("arp") or []:
        e = entry(a["mac"])
        e["ip"] = e["ip"] or a["ip"]
        e["name"] = e["name"] or a["hostname"]
        e["vendor"] = e["vendor"] or a["vendor"]
        e["net"] = a["net"]
    for c in unifi.get("clients") or []:
        if not c["mac"]:
            continue
        e = entry(c["mac"])
        # Der Name aus UniFi ist meist der, den man selbst vergeben hat
        e["name"] = c["name"] or e["name"]
        e["ip"] = c["ip"] or e["ip"]
        e["type"], e["via"], e["since"] = c["type"], c["via"], c["since"]

    leases = {le["mac"]: le for le in opn.get("leases") or []}
    piholes = {d["mac"]: d for d in pihole.get("devices") or []}
    if not out:
        # Weder OPNsense noch UniFi: wenigstens, wer in den letzten 24 h DNS gefragt hat
        cutoff = (time.time() - 86400) * 1000
        for mac, d in piholes.items():
            if (d["last_query"] or 0) >= cutoff:
                entry(mac)["ip"] = (d["ips"] or [None])[0]
    for mac, e in out.items():
        le = leases.get(mac)
        if le:
            e["name"] = e["name"] or le["hostname"]
            e["ip"] = e["ip"] or le["ip"]
        d = piholes.get(mac)
        if d:
            e["name"] = e["name"] or (d["names"] or [None])[0]
            e["vendor"] = e["vendor"] or d["vendor"]
            e["queries"], e["last_query"] = d["queries"], d["last_query"]
        e["lan"] = _in(e["ip"], net)

    def key(e):
        try:
            return (0, int(ipaddress.ip_address(e["ip"])))
        except (TypeError, ValueError):
            return (1, 0)

    return sorted(out.values(), key=key)


def _without(d: dict, *keys: str) -> dict:
    """Rohlisten stecken schon in der Geräteliste"""
    return {k: v for k, v in d.items() if k not in keys}


class Network:
    def __init__(self, opnsense: OPNsense, unifi: UniFi, pihole: PiHole, lan: str):
        self.opnsense = opnsense
        self.unifi = unifi
        self.pihole = pihole
        self.lan = lan

    async def snapshot(self) -> dict:
        opn, uni, ph = await asyncio.gather(
            self.opnsense.snapshot(), self.unifi.snapshot(), self.pihole.snapshot()
        )
        devices = merge_devices(opn, uni, ph, self.lan)
        uni = _without(uni, "clients") | (
            {"clients": len(uni["clients"])} if "clients" in uni else {}
        )
        return {
            "lan": self.lan,
            "opnsense": _without(opn, "arp", "leases"),
            "unifi": uni,
            "pihole": _without(ph, "devices"),
            "devices": devices,
        }

    async def close(self) -> None:
        await asyncio.gather(self.opnsense.close(), self.unifi.close(), self.pihole.close())
