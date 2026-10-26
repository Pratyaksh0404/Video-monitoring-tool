# NoviSentra — AI Video Surveillance Intelligence Platform

> Real-time threat detection, behavioral analysis, and automated alerting for existing CCTV infrastructure.

NoviSentra connects to your IP cameras or DVR/NVR hardware via RTSP, runs multiple AI models simultaneously on every frame, and delivers alerts with photo evidence to your team via email and Telegram. Video is processed on the machine running NoviSentra; only alert text and snapshots leave it.

---

## Contents

1. [What It Detects](#what-it-detects)
2. [Deployment Profiles](#deployment-profiles)
3. [Choose a Deployment Model](#choose-a-deployment-model)
4. [Configuration (all deployments)](#configuration-all-deployments)
5. [Option A — Local / On-Site Install (Windows or Linux)](#option-a--local--on-site-install-windows-or-linux)
6. [Option B — Docker](#option-b--docker)
7. [Option C — Linux Server with systemd + HTTPS](#option-c--linux-server-with-systemd--https)
8. [Reaching Cameras from a Cloud Server](#reaching-cameras-from-a-cloud-server)
9. [Dashboard](#dashboard)
10. [Alert Delivery](#alert-delivery)
11. [Performance Tuning](#performance-tuning-multi-camera)
12. [Configuration Reference](#configuration-reference)
13. [Verification & Troubleshooting](#verification--troubleshooting)
14. [Project Status & Known Limitations](#project-status--known-limitations)
15. [Security Checklist](#security-checklist-before-go-live)

---

## What It Detects

| Category | Alert Types |
|---|---|
| 🔫 **Weapon Detection** | Gun / Knife — attended and unattended |
| 🔥 **Fire & Smoke** | Fire Detected (sustained confirmation) |
| 😴 **Behavior** | Guard Sleeping, Phone Usage, Smoking, Idle |
| 👥 **Crowd** | Crowd Detected (configurable person threshold) |
| ⚡ **Violence** | Fight / Violence Detected, Guard Under Attack |
| 🚶 **Presence** | Guard / Staff / Worker Missing |
| 📷 **Camera Tamper** | Blackout, Obstruction, Freeze |
| 🗺 **Zone Tracking** | Patrol compliance, Movement alerts |
| 👤 **Face Recognition** | Known person identification + Unknown Person alert |

All detectors run **simultaneously** on every camera.

---

## Deployment Profiles

Switch profiles live from the dashboard — no restart required.

| Profile | Best For | Key Detections |
|---|---|---|
| `guard_monitoring` | Security guard posts | Sleeping, phone, smoking, idle, patrol compliance, missing, fight |
| `bank_security` | Bank branches | Weapon (priority), movement anomaly, face recognition, camera tamper |
| `retail_analytics` | Retail stores | Loitering, dwell analytics, crowd, idle detection, weapon, fire |
| `warehouse_ops` | Warehouses / factories | Worker sleeping, missing, phone, fire, crowd, zone movement |

---

## Choose a Deployment Model

The AI pipeline must be able to **reach the cameras over the network**. That decides where NoviSentra runs.

| Model | Where it runs | Cameras reachable? | Use when |
|---|---|---|---|
| **On-site box** (Option A or B) | A PC/mini-server on the same LAN as the DVR | Yes, directly | Default and recommended. Dashboard can still be reached remotely (see [Remote dashboard access](#remote-dashboard-access)). |
| **Cloud server + VPN to site** (Option C + Tailscale) | A VPS (e.g. Hetzner) | Only through a VPN/Tailscale link to the site | You want one central server and can install a small VPN client at each site. |
| **Cloud server only** | A VPS | **No** — a cloud server cannot see a private `192.168.x.x` DVR | Not supported without a site connector. See [Reaching Cameras from a Cloud Server](#reaching-cameras-from-a-cloud-server). |

**Hardware:** 8 GB RAM minimum for multi-camera, 4+ CPU cores recommended (inference is CPU-only), ~10 GB free disk for models and snapshots.

---

## Configuration (all deployments)

Every deployment uses the same three pieces of configuration. Do this first, then follow your chosen option.

### 1. Clone the repository

```bash
git clone https://github.com/Novtek-Consulting-Ltd/Video-monitoring-tool.git
cd Video-monitoring-tool
```

### 2. Create your `.env` (secrets)

Secrets live in a `.env` file in the project root. It is git-ignored and is loaded automatically at startup, the same way on Windows and Linux, regardless of which folder you launch from.

```bash
# Linux / macOS
cp .env.example .env
```
```powershell
# Windows PowerShell
copy .env.example .env
```

Edit `.env` and fill in the values you need. At startup NoviSentra prints which known variables are missing.

| Variable | Purpose |
|---|---|
| `BREVO_API_KEY` | Email delivery (production transport) |
| `SMTP_PASSWORD` | Email via Gmail SMTP (dev/fallback only) |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Telegram alerts |
| `NOVISENTRA_ADMIN_USER`, `NOVISENTRA_ADMIN_PASS` | First dashboard administrator |
| `CAM_3_USER`, `CAM_3_PASS` (and similar) | DVR login, referenced as `${CAM_3_USER}` in `camera_config.yaml` |
| `DATABASE_URL` | Optional. PostgreSQL URL for the multi-tenant layer (not yet active; see [Project Status](#project-status--known-limitations)) |
| `NOVTEK_ADMIN_USERNAME`, `NOVTEK_ADMIN_PASSWORD` | Optional. Platform super-admin, used by `saas/bootstrap.py` |
| `META_WHATSAPP_TOKEN`, `META_PHONE_NUMBER_ID`, `META_TEMPLATE_NAME` | Optional. WhatsApp Cloud API (code present, not yet wired in) |

> Never commit `.env`. Never put passwords or tokens in the YAML files.

### 3. Create your config files

The real config files are git-ignored (they contain site-specific addresses). Copy the templates:

```bash
cp config/camera_config.example.yaml config/camera_config.yaml
cp config/rules_config.example.yaml  config/rules_config.yaml
```
```powershell
copy config\camera_config.example.yaml config\camera_config.yaml
copy config\rules_config.example.yaml  config\rules_config.yaml
```

**Cameras** — edit `config/camera_config.yaml`:

```yaml
cameras:
  cam_1:
    name: "Main Entrance"
    source: 0                    # USB webcam (device index)
    enabled: true
    profile: guard_monitoring
  cam_3:
    name: "CAM01 — Lobby"
    source: "rtsp://DVR_IP:554/user=${CAM_3_USER}&password=${CAM_3_PASS}&channel=1&stream=0.sdp"
    enabled: true
    profile: guard_monitoring
  cam_4:
    name: "CAM02 — Corridor"
    source: "rtsp://DVR_IP:554/user=${CAM_3_USER}&password=${CAM_3_PASS}&channel=2&stream=0.sdp"
    enabled: true
    profile: guard_monitoring
```

RTSP URL format for XMEye / TSEYE / Coreprix / Xiongmai-family DVRs:

```
rtsp://<DVR_IP>:554/user=<username>&password=<password>&channel=<N>&stream=0.sdp
```

`channel=1` is CAM01, `channel=2` is CAM02, and so on. `stream=0` is the main (high-resolution) stream, `stream=1` the sub-stream. Use the sub-stream if the machine struggles.

**Alerts** — in `config/rules_config.yaml`, set `email.recipients`, `email.brevo.from_address`, and `telegram.enabled: true`. Set `whatsapp.enabled: false` (the Twilio path is retired).

### 4. Enroll faces (optional)

```
src/data/enrolled_faces/
├── Mukesh/
│   ├── photo1.jpg
│   └── photo2.jpg
└── Guard_1/
    └── photo1.jpg
```

One folder per person, one or more photos each. Encodings are cached in `enrolled_faces/.encoding_cache.pkl` and refresh automatically when photos change.

---

## Option A — Local / On-Site Install (Windows or Linux)

Best for a single site. Python 3.10+ required.

```bash
python -m venv venv
# Windows:  venv\Scripts\activate
# Linux:    source venv/bin/activate
pip install -r requirements.txt
python flask_app.py
```

> **dlib / face_recognition:** prebuilt wheels exist for most platforms. If pip has to compile it, install a C++ toolchain and CMake first (`pip install cmake`; on Ubuntu `sudo apt install build-essential cmake`).
> **Linux + OpenCV:** if you see `libGL.so.1` errors, run `sudo apt install libgl1`.

Expected startup output:

```
[Startup] Pre-loading CLIP model...
[Startup] CLIP ready.
[Startup] Pre-loading face encodings...
[Startup] Face encodings ready.
[CameraManager] cam_1 (Main Entrance) — started.
...
  NoviSentra → http://127.0.0.1:5000/login
```

Open `http://127.0.0.1:5000`, or `http://<machine-ip>:5000` from another device on the same network. The first start takes a few minutes while models download and load.

**Keep it running** so non-technical staff never touch a terminal:

- **Windows:** create a scheduled task "At startup" that runs `venv\Scripts\python.exe flask_app.py` with the project folder as the start-in directory (or use NSSM to run it as a service).
- **Linux:** use Option C.

---

## Option B — Docker

Use this when you want a repeatable install. Requires Docker and the Compose plugin.

```bash
cp .env.example .env                       # fill it in
cp config/camera_config.example.yaml config/camera_config.yaml
cp config/rules_config.example.yaml  config/rules_config.yaml

docker compose build
docker compose up -d
docker compose logs -f
```

Notes:

- The image builds `dlib`, so the first build takes several minutes.
- Config, snapshots, logs, enrolled faces and the SQLite user database are kept in **volumes** defined in `docker-compose.yml`, so they survive rebuilds. Check the volume list there and confirm the paths match your layout before first use.
- Secrets are supplied from `.env`; they are not baked into the image (`.dockerignore` excludes `.env`, `.git`, the database and snapshots).
- Stop with `docker compose down`. Update with `git pull && docker compose build && docker compose up -d`.
- **USB webcams are not available inside Docker on Windows/macOS.** Use RTSP cameras for Docker deployments.

---

## Option C — Linux Server with systemd + HTTPS

For an always-on server with a custom domain (for example `monitor.yourcompany.com`).

### 1. Prepare the server

Ubuntu 22.04+, a non-root user, and a firewall allowing only 22, 80 and 443.

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip build-essential cmake libgl1 git
sudo mkdir -p /opt/novisentra && sudo chown $USER /opt/novisentra
git clone https://github.com/Novtek-Consulting-Ltd/Video-monitoring-tool.git /opt/novisentra
cd /opt/novisentra
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt gunicorn
```

Then do [Configuration (all deployments)](#configuration-all-deployments) inside `/opt/novisentra`.

### 2. Install the service

`deploy/novisentra.service` runs the app under Gunicorn. Open it and confirm `User`, `WorkingDirectory` and the path to the venv match your server, then:

```bash
sudo cp deploy/novisentra.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now novisentra
sudo systemctl status novisentra
journalctl -u novisentra -f
```

> **Run exactly one Gunicorn worker** (use threads for concurrency). The camera pipelines, alert queue and live video streams live inside the process; multiple workers would each start their own copy of every camera.

### 3. Put HTTPS in front

Point a DNS `A` record for your domain at the server, then use Caddy (automatic certificates):

```bash
sudo apt install -y caddy
```

`/etc/caddy/Caddyfile`:

```
monitor.yourcompany.com {
    reverse_proxy 127.0.0.1:5000 {
        flush_interval -1
    }
}
```

```bash
sudo systemctl reload caddy
```

`flush_interval -1` matters: the live video (MJPEG) and the alert stream (SSE) must not be buffered. If you use nginx instead, set `proxy_buffering off;` and a long `proxy_read_timeout`.

Bind Gunicorn to `127.0.0.1:5000` so the dashboard is only reachable through HTTPS.

---

## Reaching Cameras from a Cloud Server

A VPS cannot open `rtsp://192.168.x.x/...` on a client's private network. Choose one:

1. **On-site machine (recommended).** Run Option A/B at the site. Only alerts and snapshots leave the building.
2. **Tailscale / WireGuard.** Install Tailscale on the server and on one always-on device at the site (a PC or router) that advertises the site subnet. Then use the DVR's LAN address in `camera_config.yaml`.
3. **Router port-forwarding of RTSP.** Not recommended. It exposes the DVR to the internet, and these DVRs have weak authentication.

> A purpose-built site connector ("edge agent") that streams only what the cloud needs is planned but **not built yet**.

### Remote dashboard access

For an on-site install, install [Tailscale](https://tailscale.com) on the NoviSentra machine and on your phone/laptop, sign in to the same account, and open `http://<tailscale-ip>:5000`. No port forwarding needed.

---

## Dashboard

| Tab | Purpose |
|---|---|
| **Monitor** | Live camera grid, real-time alert log, per-camera statistics |
| **Analytics** | Zone dwell time, person count trends, patrol compliance charts |
| **System Log** | Technical process logs, searchable and filterable |
| **Settings** | Live threshold tuning — changes apply immediately without restart |
| **Admin Panel** | Camera management, user management, profile switching |

Every detected event appears in the live alert log with severity colour (🔴 HIGH / 🟠 MEDIUM / ⚪ LOW), timestamp, alert type, person, zone, camera, and expandable snapshot thumbnails (3 per HIGH/MEDIUM alert).

**First login:** use the credentials from `NOVISENTRA_ADMIN_USER` / `NOVISENTRA_ADMIN_PASS` in `.env`, then change the password and create named accounts in the Admin Panel. Sessions are cleared on every server restart, so users sign in again after a restart.

---

## Alert Delivery

### Email
- Sent for HIGH and MEDIUM alerts, with 3 full-resolution snapshots attached
- Per-type cooldown (default 200 s) prevents flooding
- Unknown Person alerts are suppressed by default
- Production transport: Brevo (`BREVO_API_KEY`). Gmail SMTP is for local testing only

### Telegram
- Sent for HIGH severity alerts
- Setup: message `@BotFather` → `/newbot` → copy the token; send your bot a message; get your numeric chat ID (e.g. via `@userinfobot`); put both in `.env`
- Currently all alerts go to **one** chat ID. Per-client / per-branch recipients arrive with the multi-tenant layer

### Shift Reports
- Sent automatically on profile switch and system shutdown, summarising the outgoing session as an HTML email

---

## Performance Tuning (Multi-Camera)

In `config/rules_config.yaml`:

```yaml
pipeline:
  max_width: 640      # Downscale frames to 640px before AI processing (~9x CPU reduction)
  skip_frames: 2      # Process every 2nd frame (~2x CPU reduction)
```

| Setup | `max_width` | `skip_frames` |
|---|---|---|
| Laptop, 2–4 cameras | 640 | 2 |
| Dedicated server (8-core) | 0 (disabled) | 1 |
| Single camera, laptop | 640 | 1 |

> Snapshots and the video feed always use the original full-resolution frame.

---

## Configuration Reference

### `config/rules_config.yaml` (key sections)

```yaml
person:
  min_height: 60          # Minimum pixel height for a person detection to be tracked
  min_width: 30           # Minimum pixel width
  face_tolerance: 0.5     # Face recognition match distance (lower = stricter)

behavior:
  interval_frames: 50     # Run CLIP every N frames per tracked person
  idle_max_speed: 12.0    # Max px/s centroid movement to classify as idle
  clip_thresholds:        # Per-label CLIP minimum confidence
    SLEEPING: 0.85
    PHONE_USE: 0.50
    SMOKING: 0.70
  confirm_ratios:         # Fraction of rolling window that must agree
    SLEEPING: 0.95
    SMOKING: 0.85

fire:
  frame_interval: 20      # Run fire detection every N frames
  min_confidence: 0.55
  sustain_seconds: 6.0    # Must persist this long before alerting
  min_consecutive: 3      # Minimum consecutive positive detections

alerts:
  cooldown: 30            # Seconds between same-type alerts per person
  missing_cooldown: 30
  idle_cooldown: 60
  idle_startup_grace: 90  # Suppress idle alerts for N seconds after startup

pipeline:
  max_width: 640
  skip_frames: 2
```

### Repository layout (key paths)

```
flask_app.py            Entry point: Flask app, auth, alert dispatch
main_web.py             Per-camera AI pipeline
camera_manager.py       Camera lifecycle, RTSP reconnect, staggered startup
env_loader.py           Loads .env on Windows and Linux
email_alerter.py        Email delivery with snapshot attachments
telegram_alerter.py     Telegram delivery
meta_whatsapp_alerter.py  WhatsApp Cloud API (not yet wired in)
config/                 *.example.yaml templates (real configs are git-ignored)
deploy/novisentra.service  systemd unit
Dockerfile, docker-compose.yml
saas/                   Multi-tenant RBAC foundation (PostgreSQL; dormant)
```

---

## Verification & Troubleshooting

Run after any code change:

```bash
python check_imports.py
```

| Symptom | Likely cause / fix |
|---|---|
| Black camera tiles, slow first start | Models are still loading; wait for `[Startup] ... ready`. Use `skip_frames: 2` and `max_width: 640` |
| RTSP camera won't open | Check DVR IP, the `${CAM_*}` variables exist in `.env`, and port 554 is reachable from the machine. Try `stream=1` |
| Works at home, not elsewhere | The machine running NoviSentra must be on the cameras' network or have a VPN to it — see [Reaching Cameras](#reaching-cameras-from-a-cloud-server) |
| No Telegram alerts | `TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID` missing, `telegram.enabled` false, or you never messaged the bot first |
| No email for some alerts | Type not in `email.alert_types`, or within the cooldown window |
| Internal Server Error on every page | Auth backend cannot load. Make sure `novisentra/auth` is the SQLite version unless PostgreSQL is configured |
| `.env` values not picked up | File must be named exactly `.env` in the project root; startup prints missing variables |
| Video freezes behind a proxy | Disable proxy buffering (see HTTPS section) |

---

## Project Status & Known Limitations

**Production-ready for a single organisation:** one install per site or one server with network access to the cameras; dashboard login; multi-camera RTSP and USB; email and Telegram alerts with snapshots; profile switching.

**Not yet complete (in development):**

- **Multi-tenant hierarchy (organisation → state → city → branch) with separated data per level.** Schema, permission rules and admin endpoints exist in `saas/` and are unit-tested, but they are not active. They need a PostgreSQL server, and the login backend has not yet been switched over.
- **Per-client alert routing.** All Telegram/email alerts currently go to the single configured recipient.
- **WhatsApp.** The Meta Cloud API alerter is written but not wired in or tested; it needs an approved message template.
- **Site connector for cloud-hosted setups.** Not built; see above.
- **Central snapshot storage** across sites.

Other limitations:

- Several USB webcams plus RTSP at once on Windows can freeze; use RTSP/DVR for multi-camera deployments.
- No GPU acceleration; all inference runs on CPU.
- Recorded-video analysis is limited to uploading a file to a camera slot.

---

## Security Checklist Before Go-Live

- [ ] Change all default dashboard passwords; no shared admin account
- [ ] `.env` is present only on the server and is not in git (`git check-ignore -v .env`)
- [ ] DVR default passwords (blank, `admin`, `12345`) changed
- [ ] Dashboard served over HTTPS; Gunicorn bound to `127.0.0.1`
- [ ] Firewall open only on 22/80/443; RTSP (554) **not** exposed to the internet
- [ ] Repository kept private; old commits containing real configs scrubbed (`git filter-repo`) before sharing it
- [ ] Consent signage and data-retention policy in place for the site (see the Privacy, Terms & Consent document)
- [ ] Regular backups of `config/`, the user database and `src/data/enrolled_faces/`

---

## Author

**Pratyaksh Agrawal**
