# factory-faker
Simulated factory telemetry: Python → Sparkplug B/MQTT → Ignition 8.3 → PostgreSQL, fully containerized.

![Live tags in Ignition, fed by the simulator](docs/demo.gif)

## Why This Exists

I'm a software engineer (8 years, Python/Java/SQL) deliberately retraining into industrial software - OT/SCADA.
This project is my proof artifact: not a tutorial, but a data path made showing Sparkplug B protocol's stateful birth/data model end to end, consumed by a real SCADA platform (ignition 8.3).

## Architecture
Data flows one direction: Sensor → Device → Machine → publisher.py → Mosquitto broker (Sparkplug B/MQTT) → MQTT Engine (Ignition 8.3.10) → live tag tree in Designer.
Everything left of the broker is domain code that knows nothing about the network; everything right of it consumes a declared-at-birth, typed metric tree.
``` code
factory-faker (compose stack)
├── faker          sim clock; ticks sample every sensor each tick
│   ├── Machine cmp01                    (currently hardcoded — config-driven, see Roadmap)
│   │   ├── Device cmp01_unit   → Sensor: oil_temp
│   │   └── Device cmp01_tank   → Sensor: tank_water_temp
│   └── publisher.py            ONLY file speaking Sparkplug B
│       └── publishes → births on connect, DDATA every tick
├── broker         Mosquitto, password-authenticated (salted hash)
├── ignition       8.3.10 + MQTT Engine module (consumer)
└── postgres       idle, awaiting historian phase
```

**Design law:** Nothing below the publisherr knows the network. `publisher.py` is the only file that imports a wire-protocol library; domain classes (`Machine`, `Device`, `Sensor`) only work with prepared data.
Swapping Sparkplug B for any other transport means changing only one file.

### Sparkplug B Specifics
- `Births before data`  
  On connect, publisher publishes NBIRTH/DBIRTH, declaring every metric's datatype.
  Ticks thereafter are DDATA only, and the publisher routes them through a mirror built at birth.
  Thus, an undeclared machine/device/metric fails loudly rather than improvising a type.
- `Types are frozen at birth`  
  Enforced on the publish side, honored by consumer side automatically
## What's Implemented / What's Not
#### Implemented
- Sparkplug B publisher: births + DDATA, verified live in Ignition's tag Browser (see GIF)
- First-order-lag sensor simulation (temperature sensors)
- Full Docker compose stack: auth-enabled Mosquitto, faker, Ignition 8.3.10, Postgres (awaiting Historian Phase)
Credential hygiene: `.env`-driven secrets (gitignored), mosquitto salted-has password file, no secrets in images or git history
- Unit-tested publisher
#### Not Yet
- REBIRTH handling: the publisher does not yet honor consumer-iniated NCMD Rebirth requests. Results in that after Ignition connects, the faker needs to be restarted so births arrive post-subscription (see Execution). Issue #1
- Primaryu-host awareness (STATE publish/subscribe) - Issue #2
- Node heartbeat metrics - Issue #3
- YAML config: machine topology is currently hardcoded in `__main__.py` - Issue #4
- Historian (tag history -> Postgres), alarms, more machines, more devices, more sensors, FastAPI control plane with fault injection
## Execution
**Prereqs:** Docker + Docker Compose, Python 3.12+ (if modifying the faker itself). For inspecting broker traffic, any deskotp MQTT client works - I used MQTT Viewer pointed at `localhost:1883`

1. Configure Secrets:  
`cp .env.example .env # then edit: broker creds, Ignition admin password`

2. Generate the mosquitto password file (path per `passwd.example`):  
`docker run --rm -it eclipse-mosquitto mosquitto_passwd -c /mosquitto/config/passwd <username>`

3. Bring up the stack:
`docker compose up -d --build`

4. Ignition (one-time setup):
- Gateway at `http://localhost:8088`; log in with the `GATEWAY_ADMIN_PASSWORD` from `.env` (applies on first boot of gateway)
- Verify image is **8.3.10** - pinned for use of Strategic Partner Modules
- Install **MQTT Engine** module (Cirrus Link, trial liscense) via Config -> Modules -> Install
- Edit the default Engine connection: server URL `broker:1883` with mosquitto credentials from `.env`
- Restart the faker module after Engine connects: `docker compose restart faker` - This re-published births post-subscription, necessary for Engine to make the tag tree. (Will be resolved with REBIRTH handling)

5. Open Designer, launch/create a project and expand the Tag Browser: `Edge Nodes -> factory-faker -> cmp01 -> cmo01_unit / cmp01_tank -> oil_temp / tank_water_temp`, updating live 
## Roadmap

Tracked in Issues - highlights:

1. REBIRTH hjandling (NCMD subscribe -> re-fire birth logic) - makes the documented restart workaround into hands-free recovery
2. Primary--host awareness (optional STATE gating, spec-driven, consumer-agnostic)
3. YAML config loading + Pydantic validation; multi-machine topology via sensor registry
4. Tag history -> Postgres; alarm configuration
5. FastAPI control plane: dynamic machine creation (POST -> live NBIRTH), fault injection, LWT/NDEATH stale-data demo

## Stack
Python · paho-mqtt · pysparkplug · Docker Compose · Eclipse Mosquitto · Ignition 8.3.10 · MQTT Engine · PostgreSQL (pending)