# PyPing — Network Monitor

A production-ready Python network monitoring application with async ICMP ping, port scanning, Telegram bot, email alerts, web portal, REST API, and user management.

---

## Features

- **Auto Ping** — APScheduler pings all devices on a configurable interval (10s – 1h)
- **Ping Center** — Ping all, by device type, by location, or single device on demand
- **Ping Logs** — Full history with device name, IP, type, location, response time
- **Dashboard** — Live device wall by location, 24h response chart and availability strip (refreshes every 15s)
- **Incidents** — Every outage recorded with start, duration and cause; acknowledge with a note
- **Uptime Report** — Availability per device over 24h / 7 / 30 / 90 days, with CSV export
- **Discover** — Scan a private network (up to /22) and add the devices that answer
- **Maintenance** — Mute alerts for one device or all of them for a set time
- **Alerts** — Email & Telegram notifications when devices go down, recover or respond slowly; cooldown is per device
- **Telegram Bot** — `/pingall`, `/ping`, `/status`, `/devices`, `/scan`, and more
- **Import / Export** — CSV, XLSX, JSON, YAML device import and export
- **User Management** — Admin / Viewer roles, activate/deactivate, reset password
- **Dark Mode** — Persistent dark/light theme
- **REST API** — Full FastAPI with interactive docs at `/api/docs`

---

## Quick Start

### Windows

```cmd
cd C:\path\to\pyping

python -m venv .venv
.venv\Scripts\activate

pip install -r requirements.txt

copy .env.example .env
```

Edit `.env` with your settings (at minimum set `SECRET_KEY`), then:

```cmd
uvicorn app.main:app --reload --reload-dir app --host 127.0.0.1 --port 8000
```

Open: **http://localhost:8000**

This is the development server: it restarts when you change the code and only this computer can reach it.
It uses the database and Telegram bot from `.env`. To let other computers connect, see [Production Deployment](#production-deployment).

Register the first account — it is automatically promoted to **Admin**.

---

### Linux / Mac

```bash
cd /path/to/pyping

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt

cp .env.example .env   # edit as needed

uvicorn app.main:app --reload --reload-dir app --host 127.0.0.1 --port 8000
```

---

### Docker

```bash
cp .env.example .env   # fill in your secrets
docker compose up --build
```

---

## Upgrading to 2.0

1. Stop PyPing and back up the database (for SQLite, copy `pyping.db`).
2. Get the new code. If your copy had `.venv` in Git, pulling removes that folder: create it again as in Quick Start.
3. Start PyPing. The new tables and indexes are added automatically and existing data is kept.

Changed behaviour:

- Devices marked **Always ping** are checked even while auto-ping is off.
- Alert cooldown counts per device instead of per rule.
- `GET /dashboard/stats` returns `history_24h` in 30-minute buckets instead of the raw `ping_history_24h`.

---

## Forgotten Password

Run this on the PyPing computer. It asks for the new password without showing it:

```cmd
.venv\Scripts\python reset_password.py you@example.com
```

Leave out the email to list the accounts. PyPing can stay running.

---

## Fix Admin Permissions (first run only)

If you registered before the auto-promote logic was in place, run once:

```cmd
.venv\Scripts\python fix_admin.py
```

This sets `is_superuser = True` for all admin-role accounts in the database.

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | `sqlite+aiosqlite:///./pyping.db` | Database — use `postgresql+asyncpg://` for production |
| `SECRET_KEY` | — | **Required.** Secret that signs logins (min 32 chars). Changing it logs everyone out. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `480` | JWT token lifetime (8 hours) |
| `GOOGLE_CLIENT_ID` | — | Google OAuth2 client ID (optional) |
| `GOOGLE_CLIENT_SECRET` | — | Google OAuth2 client secret (optional) |
| `TELEGRAM_BOT_TOKEN` | — | Telegram bot token from @BotFather |
| `TELEGRAM_ALLOWED_USER_IDS` | — | Comma-separated Telegram user IDs allowed to use the bot. Leave empty to allow everyone. |
| `SMTP_HOST` | `smtp.gmail.com` | SMTP server |
| `SMTP_PORT` | `587` | SMTP port |
| `SMTP_USER` | — | SMTP username |
| `SMTP_PASSWORD` | — | SMTP password |
| `SMTP_TLS` | `true` | Use STARTTLS |
| `SMTP_FROM` | — | From address for alert emails |
| `APP_NAME` | `PyPing` | Application display name |
| `APP_BASE_URL` | `http://localhost:8000` | Base URL (used in alert emails) |
| `LOG_LEVEL` | `INFO` | Logging level |

Generate a `SECRET_KEY`:

```cmd
.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(48))"
```

> **Never commit `.env`, `*.db` or `logs/`.** They hold secrets, password hashes and network details. Logs from before December 2026 may also contain the Telegram bot token; newer ones hide it.
> If one is ever pushed, replace the bot token (`/revoke` in @BotFather) and `SECRET_KEY`, and change all passwords. Deleting the file is not enough: it stays in the Git history.

---

## Settings Page

These are changed in the app under **Settings** (admin) and apply without a restart.

| Setting | Default | Allowed | Description |
|---------|---------|---------|-------------|
| Ping interval seconds | `60` | 10 – 86400 | How often all devices are pinged |
| Ping timeout ms | `1000` | 100 – 10000 | How long to wait for a reply |
| Ping retries | `3` | 1 – 10 | Attempts before a device counts as down |
| Max concurrent pings | `50` | 1 – 200 | Pings running at the same time |
| Max scan ports | `1000` | 1 – 65535 | Ports checked per port scan |
| Scheduler enabled | On | On / Off | Automatic pinging |
| Log retention days | `0` | 0 – 3650 | Delete older ping logs; `0` keeps them all |
| Allow registration | On | On / Off | Let anyone create a viewer account from the login page |

---

## Telegram Bot Setup

1. Open Telegram → search **@BotFather** → send `/newbot`
2. Copy the token into `.env`:
   ```env
   TELEGRAM_BOT_TOKEN=7123456789:AAFxxxxxxxxxxxxxxxxx
   ```
3. Get your user ID — search **@userinfobot** on Telegram, send any message, it replies with your ID:
   ```env
   TELEGRAM_ALLOWED_USER_IDS=123456789
   ```
   Multiple users: `TELEGRAM_ALLOWED_USER_IDS=123456789,987654321`  
   Leave empty to allow anyone.

4. Restart the server — you'll see `Telegram bot started.` in the logs.

### Bot Commands

| Command | Description |
|---------|-------------|
| `/pingall` | Ping ALL active devices and show full results |
| `/ping <ip_or_name>` | Ping a single device |
| `/status` | Network overview — online / offline counts |
| `/devices` | List all devices with status |
| `/devices online` | Only online devices |
| `/devices offline` | Only offline devices |
| `/scan <ip_or_name> [ports]` | Port scan a device |
| `/alerts` | Show active alert rules |
| `/incidents` | Devices that are down now, and for how long |
| `/mute <device\|all> <minutes>` | Mute alerts for a device, or all of them |
| `/pause` | Pause auto-ping scheduler |
| `/resume` | Resume auto-ping scheduler |
| `/help` | Show all commands |

---

## Google SSO Setup (optional)

1. Go to [console.cloud.google.com](https://console.cloud.google.com) → APIs & Services → Credentials
2. Create OAuth 2.0 Client ID (Web application)
3. Add to Authorized redirect URIs:
   ```
   http://localhost:8000/api/v1/auth/google/callback
   ```
4. Copy into `.env`:
   ```env
   GOOGLE_CLIENT_ID=your-client-id
   GOOGLE_CLIENT_SECRET=your-client-secret
   ```

---

## Import Devices

Go to **Import / Export** page and upload a file. Supported formats: **CSV, XLSX, JSON, YAML, DOCX**

Example CSV:

```csv
name,ip,model,device_type,location,notes
Router-01,192.168.1.1,Cisco ISR,router,Server Room,Core router
Switch-01,192.168.1.2,HP ProCurve,switch,Floor 1,Access switch
Camera-01,192.168.2.10,,camera,Lobby,Front entrance
NAS-01,192.168.1.20,Synology DS920+,nas,Server Room,
```

Tick **Update existing devices** to update matches by name or IP instead of skipping duplicates. Rows with an unknown device type or invalid IP are skipped and listed.

Files exported from PyPing can be imported again.

### Supported Device Types

`router` `switch` `access_point` `firewall` `load_balancer` `modem` `vpn_gateway` `wireless_controller`  
`server` `web_server` `database_server` `mail_server` `dns_server` `file_server` `hypervisor`  
`nas` `san`  
`workstation` `laptop` `tablet` `phone` `voip_phone`  
`printer` `scanner`  
`camera` `nvr` `dvr`  
`ups` `pdu`  
`iot` `smart_tv` `raspberry_pi` `plc`  
`pos` `other`

---

## User Management

| Role | Permissions |
|------|-------------|
| **Admin** | Full access — manage devices, users, settings, alerts, import, discovery, mutes |
| **Viewer** | View everything except users; can ping and port-scan devices and export |

- First registered user is automatically promoted to Admin
- Admins can change roles, reset passwords, activate/deactivate accounts
- Profile name and password editable from the sidebar (bottom-left avatar)

---

## API Quick Reference

Base path: `/api/v1/`

```
GET    /devices                        List devices (page, status, device_type, search)
POST   /devices                        Create device  [admin]
GET    /devices/{id}                   Get device
PUT    /devices/{id}                   Update device  [admin]
DELETE /devices/{id}                   Delete device  [admin]
POST   /devices/{id}/ping              Ping device now
POST   /devices/ping-bulk              Ping multiple devices by filter
GET    /devices/locations              List distinct locations
GET    /devices/{id}/logs              Ping logs of one device (page)
POST   /devices/{id}/scan              Port scan (ports: common, web, db, remote, 80,443 or 1-1000)

GET    /logs                           Ping logs (page, device_id, status, search, date_from, date_to)
DELETE /logs/clear                     Delete logs (older_than_days, device_id)  [admin]

GET    /alerts                         List alert rules
POST   /alerts                         Create alert rule  [admin]
PUT    /alerts/{id}                    Update alert rule  [admin]
DELETE /alerts/{id}                    Delete alert rule  [admin]

GET    /settings                       List all settings
PUT    /settings/{key}                 Update setting  [admin]
POST   /settings/test-smtp             Test SMTP connection  [admin]
POST   /settings/test-telegram         Test Telegram bot  [admin]

GET    /scheduler/status               Auto-ping state, interval and next run
POST   /scheduler/pause                Pause auto-ping  [admin]
POST   /scheduler/resume               Resume auto-ping  [admin]
POST   /scheduler/trigger              Run ping cycle now (force)  [admin]

POST   /import                         Upload import file  [admin]
GET    /export?format=csv|xlsx|json|yaml   Download export

GET    /dashboard/stats                Summary stats, active devices, 24h history in 30-minute buckets

GET    /devices/{id}/uptime            Uptime for 24h / 7 days / 30 days + 24h history
GET    /incidents                      Outages (state=all|open|resolved, device_id, page)
POST   /incidents/{id}/acknowledge     Acknowledge with an optional note  [admin]
GET    /maintenance                    Active alert mutes
POST   /maintenance                    Mute alerts (minutes, optional device_id, reason)  [admin]
DELETE /maintenance/{id}               End a mute early  [admin]
GET    /reports/uptime                 Availability per device (days, format=json|csv)
GET    /discovery/suggest              This server's network  [admin]
POST   /discovery/scan                 Ping a private network (cidr)  [admin]
POST   /discovery/add                  Add several devices  [admin]

GET    /users-admin                    List all users  [admin]
PUT    /users-admin/{id}/role          Change user role  [admin]
PUT    /users-admin/{id}/active        Activate / deactivate user  [admin]
PUT    /users-admin/{id}/password      Reset user password  [admin]
DELETE /users-admin/{id}               Delete user  [admin]
```

Full interactive docs: **http://localhost:8000/api/docs**

---

## Tests

```cmd
.venv\Scripts\python -m pytest -q
```

Tests use a temporary database and never touch `pyping.db` or the Telegram bot.

---

## Production Deployment

```bash
# PostgreSQL
DATABASE_URL=postgresql+asyncpg://user:password@localhost/pyping

# Install asyncpg driver
pip install asyncpg

# Use one worker: the scheduler and Telegram bot run inside the app
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

- Place behind **nginx** or **Caddy** with HTTPS
- Use **systemd** or **supervisor** to keep the process running
- Turn off **Allow registration** in Settings once everyone has an account
- Set **Log retention days** in Settings to stop the ping log growing forever (default 0 keeps everything)

---

## Project Structure

```
pyping/
├── app/
│   ├── auth/            # FastAPI-Users auth, JWT, Google SSO, dependencies
│   ├── models/          # SQLAlchemy models (Device, PingLog, User, Setting)
│   ├── routers/         # API endpoints (devices, logs, alerts, settings, users…)
│   ├── schemas/         # Pydantic schemas
│   ├── services/        # Ping engine, alert service, import/export
│   ├── scheduler/       # APScheduler tasks
│   ├── telegram/        # Telegram bot handlers
│   ├── static/          # Shared CSS and JavaScript
│   ├── templates/       # Jinja2 HTML templates (Tailwind + Alpine.js)
│   ├── config.py        # Settings from .env
│   ├── database.py      # Async SQLAlchemy engine
│   └── main.py          # FastAPI app, lifespan, routes
├── tests/               # Automated tests
├── reset_password.py    # Set a new password when you can't log in
├── fix_admin.py         # One-time script to fix admin permissions in DB
├── requirements.txt
├── .env.example
├── docker-compose.yml
└── README.md
```

---

## License

MIT
