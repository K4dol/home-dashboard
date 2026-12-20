# Configuration

Everything the dashboard shows comes from one file, `dashboard.yaml`. You can edit it in the
browser (**Settings → Setup**, admins only) or by hand. A complete example with placeholders is
[`config/dashboard.example.yaml`](../config/dashboard.example.yaml).

* **Where it lives:** `DATA_DIR/dashboard.yaml` (default `data/dashboard.yaml`; with the systemd
  setup `/var/lib/homedash/dashboard.yaml`). Set `CONFIG_FILE` in `.env` to use another path.
* **No file yet?** The dashboard starts empty and the setup page creates the file.
* **After a change by hand:** restart the service. Saving in the setup page asks for a restart
  and does it for you (systemd or Docker).
* **Invalid file:** the dashboard refuses to start and logs what is wrong (for example an entity
  of the wrong domain for a role). The setup page checks the same before it saves.

## The security model in one paragraph

The browser never talks to Home Assistant. The backend holds the HA token and passes on only the
entities named in `dashboard.yaml`. It also allows only the actions that fit each entity (switching a
light on, never reconfiguring Home Assistant). Roles marked *switchable* in
[modules.md](modules.md), room entries such as lights and covers, and `extra.controls` may be
switched. Everything else is display only. There is no separate allowlist to maintain: what you
configure is what the browser may see.

## General

```yaml
general:
  title: Home          # shown in the header, the browser tab and the installed app
  language: en         # default language, en or de; everyone can switch in the settings
  locale: ""           # number/date format, e.g. de-AT or en-US; empty = by language
```

## Modules

Each feature is a module with **roles** filled by your entities. Turn a module off with
`enabled: false` or leave it out. Roles you don't fill simply hide their cards. Most pages work
with only a few roles.

```yaml
modules:
  energy:
    entities:
      pv_power: sensor.your_pv_power
      home_power: sensor.your_house_consumption
      grid_power: sensor.your_grid_power        # positive = import
      pv_strings:                               # an "items" role: named entries
        - { name: Roof, power: [sensor.your_pv_roof_power], energy: [sensor.your_pv_roof_energy] }
    options:
      currency: "€"
  heating:
    enabled: false
```

All modules, roles, typical units and options are listed in **[modules.md](modules.md)**.

### What you need for the main pages

| Page | Minimum | Nice to have |
|---|---|---|
| Overview | nothing – it shows whatever modules are on | `people.persons`, `weather.forecast` |
| Energy | `energy.pv_power`, `home_power`, `grid_power` (power in W or kW) | battery (`battery_power`, `battery_soc`), meters (`grid_import_energy` …) for daily balances, `price` |
| Heating | any of the heat pump roles | `supply`, `return` and `flow` (l/min) to calculate heat output |
| Weather | `weather.forecast` (any HA weather entity) | a local station for live values |
| Car | `car.soc` | wallbox roles (`charge_power`, `mode` …); TeslaMate for trips |
| Camera | `camera.camera` | go2rtc for live view and talk-back |

### No Victron, no evcc, no Nibe? No problem

Nothing depends on a brand. The energy page needs three power sensors:

* **PV power** – what your inverter produces now (W or kW).
* **Home consumption** – what the house uses now. If your system has no such sensor, make a
  template sensor: `pv + grid + battery` (with grid positive on import and battery positive on
  discharge).
* **Grid power** – positive when you import, negative when you export. If your meter reports
  import and export as two sensors, a template sensor `import - export` does it.

Daily balances (self-sufficiency, consumption by source) additionally need *total* energy meters
(`state_class: total_increasing`, kWh) for grid import and export, and for the battery if you have one.
The [HA energy dashboard](https://www.home-assistant.io/docs/energy/) needs the same
sensors, so if it works there, it works here.

Sign conventions differ between systems. If the flow arrows point the wrong way, make a
template sensor with the opposite sign.

## Rooms

Rooms are edited under **Settings → Setup → Rooms** or in the file:

```yaml
rooms:
  - id: living              # a-z, 0-9, - and _
    name: Living room
    icon: sofa              # Material Design icon name (pictogrammers.com/library/mdi)
    group: Ground floor     # rooms with the same group share a tab
    lights:   [{ entity: light.your_ceiling, name: Ceiling }]
    covers:   [{ entity: cover.your_blind }]
    scenes:   [{ entity: scene.your_movie }]
    climates: [{ entity: climate.your_thermostat }]
    switches: [{ entity: switch.your_socket, name: Socket }]
    selects:  [{ entity: select.your_fan_mode }]
    sirens:   [{ entity: lock.your_front_door }]   # need a second tap
    sensors:  [{ entity: sensor.your_temperature, name: Temperature }]
```

Everything under `lights`, `covers`, `scenes`, `climates`, `switches`, `selects` and `sirens` may
be switched by users with the *control* permission. `sensors` are display only. Entries under
`sirens` (sirens, locks) need a second tap to confirm.

## Users and permissions

* **Admin** – everything, including users and the setup page.
* **User** – sees the pages an admin grants. *Control* allows switching, *Camera* allows camera
  images and live view.
* **Guest** – logs in by scanning a QR code (Settings → Guest access) for `guest_hours` (default
  24). Guests have no account, are never admin, and see only what you allow for guests.

Create the first admin on the command line (see the README), then add everyone else under
**Settings → Users**.

## Notifications (web push)

The dashboard sends its own push notifications to phones and browsers that subscribed in the
settings (on iPhone: add the dashboard to the home screen first). Every event is one entity
changing to a state:

```yaml
notify:
  camera: camera.your_front_door      # still image for events with camera: true
  cooldown_s: 120                     # same event not again within this time
  groups:
    camera: { title: Camera, info: Person or vehicle at the door }
  events:
    person:
      entity: binary_sensor.your_front_door_person
      title: Person at the door
      icon: walk                      # Material Design icon name
      camera: true                    # attach a snapshot (only sent to users with camera right)
      group: camera                   # one switch in the settings for the whole group
      url: /camera/                   # opened when tapping the notification
    washer_done:
      entity: sensor.your_washer_state
      to: finished                    # state that triggers ("*" = every new value)
      title: Washing machine finished
      remind: "20:00"                 # remind daily at this time while it stays in that state
```

More fields (`at`, `when`, `skip`, `clear`, `delay_s`, `nearer`, `lookups`) are documented in
[`src/homedash/config.py`](../src/homedash/config.py) (`NotifyEvent`).

Every entity a notification reads (`entity`, `when`, `camera`, `nearer` and `{sensor.…}` in the
texts) is visible to the browser too, read only.

Web push needs HTTPS (a reverse proxy with a certificate). On plain HTTP the settings say so.

## Camera live view (go2rtc)

Snapshots and recordings work through Home Assistant. **Live view with sound and talk-back** needs
[go2rtc](https://github.com/AlexxIT/go2rtc) next to the dashboard:

1. Copy `deploy/go2rtc.example.yaml` to `deploy/go2rtc.yaml` and adjust the stream names.
   It is not in git, because it names your cameras.
2. Put `CAMERA_HOST`, `CAMERA_USER`, `CAMERA_PASSWORD` into `.env` (go2rtc reads them from there).
3. Name the streams in `dashboard.yaml`:

```yaml
live:
  streams: { front_door: Front door }   # go2rtc stream → label
  talk: front_door_talk                 # stream with back channel (needs control permission)
```

go2rtc listens only on 127.0.0.1. The dashboard proxies it and checks the camera permission.
WebRTC uses port 8555 (TCP and UDP). From outside your network, forward that port as well.

Recordings from a NAS (camera uploads by FTP, the dashboard reads them read-only over SMB) are set
up with `NAS_*` in `.env`.

## Robot vacuums

```yaml
vacuum:
  upstairs:
    entity: vacuum.your_robot
    name: Robot
    floor: Upstairs           # shown when there are several robots
    exclude: [99]             # segments never cleaned
    presets:
      - { key: kitchen, label: Kitchen, rooms: [3] }
```

Rooms are the vacuum's segments (as the integration reports them). See `VacuumConfig` in
[`config.py`](../src/homedash/config.py) for settings applied before every cleaning and option
groups.

## Other sections

| Section | What it does |
|---|---|
| `links` | Tiles on the server page: `{ name, url, ip, note }` |
| `plants` | Soil moisture sensors with watering reminders: `{ id, name, moisture, battery }` |
| `mesh` | MeshCore companion radio over TCP: `{ host, port, repeater }` |
| `shelly` | Watches Shelly devices in HA and reports outages. If HA loses a Shelly, the dashboard can still switch it directly (on/off only) |
| `extra` | Additional entities for your own extensions: `entities` (visible), `controls` (switchable), glob patterns allowed |
| `plugins` | Settings of private extensions, see [plugins.md](plugins.md) |

## Settings in `.env`

Secrets and addresses go into `.env` next to the code, never into `dashboard.yaml`. See
[`.env.example`](../.env.example) for every option: Home Assistant address and token, TeslaMate,
camera, NAS, Proxmox, Docker, OPNsense, UniFi, Pi-hole, Speedtest Tracker, MeshCore and Shelly
passwords. Every external service is optional, and its page only appears when it is configured.
