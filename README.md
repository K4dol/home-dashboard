# Home Dashboard

A fast, phone-first dashboard for [Home Assistant](https://www.home-assistant.io/), with its own
users and permissions. It replaces the HA app for everyday use: family members and guests get
the switches and pages you allow, and never see Home Assistant itself.

![Overview and energy page on a desktop](docs/screenshots/overview.png)

<p>
  <img src="docs/screenshots/phone-overview.png" width="24%" alt="Overview on a phone">
  <img src="docs/screenshots/phone-energy.png" width="24%" alt="Energy page on a phone">
  <img src="docs/screenshots/phone-rooms.png" width="24%" alt="Rooms on a phone">
  <img src="docs/screenshots/setup.png" width="24%" alt="Setup page">
</p>

*Screenshots show the built-in demo with made-up values.*

## What it does

* **Overview** – weather, who is home, energy at a glance, what is running right now (washing
  machine, robot vacuum, car charging), camera, quick actions.
* **Rooms** – lights, blinds, scenes, thermostats, sockets per room.
* **Energy** – live power flow, daily balance and self-sufficiency, consumers, dynamic price,
  PV strings, home battery. Works with any inverter or battery that has power sensors in HA.
* **Heating** – heat pump status, heat output and COP, compressor cycles, buffers, circuits.
* **Car** – charge level and wallbox; trips and charging history from
  [TeslaMate](https://github.com/teslamate-org/teslamate) (optional).
* **Camera** – snapshots, detections, recordings from a NAS, live view with sound and
  talk-back through [go2rtc](https://github.com/AlexxIT/go2rtc) (optional).
* **Devices** – appliances, robot vacuums with rooms, 3D printer, pool, pets, plants.
* **Server and network** – Proxmox, Docker, OPNsense, UniFi, Pi-hole, Speedtest Tracker
  (all optional, read-only).
* **Web push notifications** with camera snapshots, grouped and switchable per user.
* **Users and permissions** – admin, user, guest by QR code; per page, switching and camera.
* **German and English**, light and dark, installable as an app (PWA).

Every feature is a **module** you switch on and fill with your own entities, in the browser
(**Settings → Setup**) or in a YAML file. Cards whose sensors you don't have are hidden.

## Who it is for

People who run Home Assistant and want a clean dashboard for the whole household. You should be
comfortable with a Linux server (or Docker) and with finding entity ids in Home Assistant. No
programming needed for the normal setup.

## Prerequisites

* Home Assistant (any installation type) and a **long-lived access token**. Best create a
  separate, non-admin HA user, e.g. "dashboard": *HA → that user's profile → Security →
  Long-lived access tokens*.
* A machine that can reach Home Assistant: a small Debian server, VM or Proxmox LXC
  (it runs fine in an LXC with 2 GB RAM) **or** any host with Docker.
* For building the frontend: Node.js 22 and npm. For the backend: [uv](https://docs.astral.sh/uv/)
  (it brings Python 3.12 itself).
* Optional: a reverse proxy with HTTPS (needed for push notifications and for access from
  outside), go2rtc for camera live view, TeslaMate for car trips.

## Try it first (demo, 2 minutes)

The demo runs on made-up values and needs no Home Assistant:

```bash
git clone https://github.com/K4dol/home-dashboard.git
cd home-dashboard
uv sync
(cd web && npm ci && npm run build)
uv run python -m homedash.auth add admin          # asks for a password (min. 10 characters)
DEMO=true CONFIG_FILE=config/dashboard.example.yaml uv run python -m homedash.app
```

Open <http://localhost:8080> and log in.

## Installation

### Option A: Docker

```bash
git clone https://github.com/K4dol/home-dashboard.git
cd home-dashboard
cp .env.example .env            # fill in HA_URL and HA_TOKEN
docker compose up -d --build
docker compose exec homedash python -m homedash.auth add admin
```

Open `http://YOUR_HOST:8080`, log in, go to **Settings → Setup**.
Set `TZ` (e.g. `TZ=Europe/Berlin` in `.env`): daily values are counted from local midnight.

### Option B: Debian server or Proxmox LXC with systemd (no Docker)

On the server, once, as root (tested on Debian 13):

```bash
curl -fsSL https://raw.githubusercontent.com/K4dol/home-dashboard/master/deploy/setup-lxc.sh -o setup-lxc.sh
less setup-lxc.sh               # read it first
bash setup-lxc.sh
```

On your computer (needs `ssh` as root to the server, `rsync`, Node.js):

```bash
git clone https://github.com/K4dol/home-dashboard.git
cd home-dashboard
DEPLOY_TARGET=root@YOUR_SERVER:/opt/homedash/ scripts/deploy.sh
```

The first run creates `/opt/homedash/.env` on the server and stops. Fill in `HA_URL` and
`HA_TOKEN` there, run `deploy.sh` again, then create the first user on the server:

```bash
cd /opt/homedash && runuser -u homedash -- env DATA_DIR=/var/lib/homedash \
  .venv/bin/python -m homedash.auth add admin
```

Open `http://YOUR_SERVER:8080`, log in, go to **Settings → Setup**. Later updates:
`git pull`, then `deploy.sh` again. Users and configuration live in `/var/lib/homedash` and
survive every update. Logs: `journalctl -u homedash -f`.

### HTTPS and access from outside

Put a reverse proxy with a certificate in front, for example [Caddy](https://caddyserver.com/):

```
home.example.com {
    reverse_proxy YOUR_SERVER:8080
}
```

Then set `COOKIE_SECURE=true` and `FORWARDED_ALLOW_IPS=<IP of the proxy>` in `.env`, so the
login rate limit sees the real client addresses.

## Configuration

1. **Settings → Setup → Modules:** switch on what you have (energy, heating, car, camera …).
   For each module, pick your entities for its roles. The pickers offer only entities of a
   fitting kind. Leave out what you don't have.
2. **Settings → Setup → Rooms:** add rooms with their lights, blinds, thermostats …
3. Save and restart (one button).
4. **Settings → Users:** add people and choose their pages and rights.

Everything ends up in `dashboard.yaml` in the data folder, which you can also edit by hand.

* **[docs/configuration.md](docs/configuration.md)** – step-by-step guide: rooms, notifications,
  camera live view, vacuums, what each page needs, energy without Victron/evcc.
* **[docs/modules.md](docs/modules.md)** – every module and role with meaning, typical unit
  and an example placeholder.
* **[config/dashboard.example.yaml](config/dashboard.example.yaml)** – a complete example.
* **[docs/plugins.md](docs/plugins.md)** – private extensions for things only your home has.

### Entities at a glance

Examples use placeholders: replace `sensor.your_…` with your own entity ids.

| Placeholder (role) | Meaning | Unit | Example integration |
|---|---|---|---|
| `sensor.your_pv_power` (`energy.pv_power`) | PV power now | W or kW | [Fronius](https://www.home-assistant.io/integrations/fronius/), [SolarEdge](https://www.home-assistant.io/integrations/solaredge/), [Victron (HACS)](https://github.com/sfstar/hass-victron), [evcc (HACS)](https://github.com/marq24/ha-evcc) |
| `sensor.your_house_consumption` (`energy.home_power`) | House consumption now | W or kW | as above, or a template sensor |
| `sensor.your_grid_power` (`energy.grid_power`) | Grid power, positive = import | W or kW | as above, or your smart meter |
| `sensor.your_battery_soc` (`energy.battery_soc`) | Home battery level | % | as above |
| `sensor.your_grid_import_energy` (`energy.grid_import_energy`) | Grid import meter (total) | kWh | as above |
| `sensor.your_electricity_price` (`energy.price`) | Electricity price now | €/kWh | [EPEX Spot (HACS)](https://github.com/mampfes/ha_epex_spot), Tibber, Nord Pool |
| `binary_sensor.your_compressor_running` (`heating.compressor`) | Heat pump compressor | on/off | [myUplink (Nibe)](https://www.home-assistant.io/integrations/myuplink/), any heat pump |
| `sensor.your_supply_temperature` (`heating.supply`) | Supply temperature | °C | any heat pump |
| `weather.your_forecast` (`weather.forecast`) | Weather and forecast | – | [Met.no](https://www.home-assistant.io/integrations/met/) |
| `sensor.your_outdoor_temperature` (`weather.temperature`) | Local weather station | °C | [Ecowitt](https://www.home-assistant.io/integrations/ecowitt/) |
| `sensor.your_car_battery` (`car.soc`) | Car charge level | % | [Tesla Fleet](https://www.home-assistant.io/integrations/tesla_fleet/), [Teslemetry](https://www.home-assistant.io/integrations/teslemetry/), any car |
| `sensor.your_wallbox_power` (`car.charge_power`) | Charging power | W or kW | evcc, any wallbox |
| `camera.your_front_door` (`camera.camera`) | Camera | – | [Reolink](https://www.home-assistant.io/integrations/reolink/) |
| `vacuum.your_robot` (`vacuum`) | Robot vacuum with rooms | – | [Dreame (HACS)](https://github.com/Tasshack/dreame-vacuum), [Roborock](https://www.home-assistant.io/integrations/roborock/) |
| `sensor.your_printer_print_status` (`printer`) | 3D printer | – | [Bambu Lab (HACS)](https://github.com/greghesp/ha-bambulab) |
| `person.your_name` (`people.persons`) | Who is home | – | HA persons |

The full list (about 210 roles in 21 modules) is in [docs/modules.md](docs/modules.md).

## Security

* The Home Assistant token stays on the server. The browser talks only to the dashboard.
* The browser sees only entities you configured and can only call services that fit them
  (switching a light, never reconfiguring HA). Roles are display-only unless marked switchable.
* Every API call needs a login; logins are rate-limited. Passwords are stored as bcrypt hashes.
* Admin, switching and camera rights are checked in the backend for every request.
* Credentials for other services (TeslaMate, NAS, Proxmox …) live only in `.env` and are used
  read-only.

## Known limitations

* One Home Assistant instance per dashboard.
* Some cards follow the data shape of a specific integration: the price chart needs the
  `data` attribute of EPEX Spot, the 3D printer page the entity names of the Bambu Lab
  integration, vacuum rooms the segments of Dreame/Roborock-style integrations, car trips
  TeslaMate. Without these, the cards stay hidden.
* The network page reads OPNsense, UniFi, Pi-hole and Speedtest Tracker directly (not through
  HA).
* Push notifications need HTTPS. On iPhone, add the dashboard to the home screen first.
* Interface in German and English only. Translations live in `web/src/lib/i18n/`.
* Tested with one real home and with a fresh Home Assistant demo instance. Your integrations may
  name things differently. Please open an issue.

## Development

```bash
uv sync && (cd web && npm ci)
DEMO=true CONFIG_FILE=config/dashboard.example.yaml uv run python -m homedash.app &
(cd web && npm run dev)          # http://localhost:5173, API proxied to :8080
```

Checks before a pull request: `uv run pytest`, `uv run ruff check src tests scripts`,
`cd web && npx svelte-check && npm run i18n && npm run build`.
New roles: edit `src/homedash/modules.py`, then `uv run python scripts/modules_doc.py`.

## License

[MIT](LICENSE). Not affiliated with Home Assistant or any of the integrations named here.
