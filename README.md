# TurfSplit — Partitionable Turf & Court Operations

A full-stack sports venue booking and live operations manager designed around real turf-complex logistics:
- One outdoor **11v11 grass turf** split into four **5v5 quadrants (`A`, `B`, `C`, `D`)** that also combine into **North 7v7 (`A+B`)**, **South 7v7 (`C+D`)**, or **Full 11v11 (`A–D`)**.
- Two **covered side courts (`Court 1`, `Court 2`)** that remain playable when **Rain Mode** closes the outdoor turf.
- Live WebSocket updates across **Captain (phone, no account)**, **Manager Desk (signed in)**, and **Groundsman Board (signed in)**.
- Atomic overlap locks (`zone_locks` unique constraint), live standby release claim races, floodlight-hour tracking, extension requests, and a post-day split-efficiency summary with CSV export.

> All project files live inside `d:\Portfolio\turfsplit` (separate from the portfolio repo).

---

## Tech Stack

- **Frontend:** React 19, TypeScript, Vite (`frontend/`)
- **Backend:** Python, FastAPI, SQLAlchemy 2.0, WebSockets (`backend/`)
- **Database:** SQLite by default (`turfsplit.db`), PostgreSQL-ready via `DATABASE_URL`
- **Fonts:** Self-hosted `Space Grotesk` & `IBM Plex Mono` (`@fontsource/*`)

---

## Quick Start (Windows PowerShell)

### 1. Environment file
Copy `.env.example` to `.env` if not already present (a local dev `.env` is included here):
```powershell
Copy-Item .env.example .env
```
Change `SECRET_KEY`, `SEED_MANAGER_PASSWORD`, and `SEED_GROUNDSMAN_PASSWORD` before deploying anywhere public, and set `COOKIE_SECURE=true` behind HTTPS.

### 2. Backend setup
```powershell
python -m venv backend\.venv
backend\.venv\Scripts\pip install -r backend\requirements-dev.txt
```

### 3. Frontend setup
*(Use `npm.cmd` on Windows if PowerShell script execution policy blocks `npm.ps1`.)*
```powershell
npm.cmd install --prefix frontend
```

### 4. Run both servers
Option A — helper script:
```powershell
.\start.ps1
```
Option B — two terminals:
```powershell
# Terminal 1 (API on http://127.0.0.1:8000)
Set-Location backend
.\.venv\Scripts\python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2 (Frontend on http://localhost:5173)
Set-Location frontend
npm.cmd run dev
```

Open **http://localhost:5173**.

---

## Demo Accounts & Sample Data

When `DEMO_MODE=true` in `.env`, local demo accounts are seeded automatically on startup:

| Role | Email | Password | Home Screen |
| --- | --- | --- | --- |
| **Manager** | `manager@turfsplit.local` | `turf-manager-demo` | `/staff` & `/summary` |
| **Groundsman** | `grounds@turfsplit.local` | `turf-grounds-demo` | `/grounds` |
| **Captain / Walk-In** | *(no account required)* | — | `/`, `/standby`, `/booking/:code` |

After signing in as **Manager** on `/staff`, click **Load Demo Day** to populate realistic overlapping 5v5/7v7/11v11/Court bookings, a wet corner on Pitch D, a released no-show slot open on **Standby**, a pending extension request, active floodlights, and field incidents.

---

## Running Automated Tests (Windows)

Backend rule, security, and **multi-threaded concurrency tests** (`Full 11v11` vs `Pitch C` race, dual standby claim race, Rain Mode isolation, extension conflict, RBAC, HTTP-only cookies, origin checks, rate limiting, summary math):
```powershell
Set-Location backend
.\.venv\Scripts\python -m pytest -v
```

Frontend typecheck + production build:
```powershell
Set-Location frontend
npm.cmd run build
```

---

## Switching from SQLite to PostgreSQL

1. Install a Postgres driver in the backend venv:
   ```powershell
   backend\.venv\Scripts\pip install "psycopg[binary]"
   ```
2. Update `DATABASE_URL` in `.env`:
   ```env
   DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/turfsplit
   ```
3. Restart the API server — tables and unique constraints (`uq_zone_lock_date_slot_unit`) are created automatically using portable SQLAlchemy 2.0 ORM definitions.

---

## Production Split Deploy (Vercel Frontend + Render Backend)

Vercel hosts the React + Vite frontend (`frontend/vercel.json` handles SPA routing). Because SQLite files and long-running WebSockets need a persistent backend process, deploy the FastAPI API + PostgreSQL separately (e.g., Render using the included `render.yaml` Blueprint and `backend/Dockerfile`):

1. **Backend on Render:** Connect `https://github.com/arvindhraj56-hue/turfsplit` → **New → Blueprint** (reads `render.yaml`), choose strong values for `SEED_MANAGER_PASSWORD` and `SEED_GROUNDSMAN_PASSWORD`, and deploy.
   - `COOKIE_SECURE=true` and `COOKIE_SAMESITE=none` are pre-set for cross-site HTTP-only cookies between `*.vercel.app` and `*.onrender.com`.
   - `ALLOWED_ORIGINS=https://turfsplit-host.vercel.app` is pre-set.
2. **Frontend on Vercel (`turfsplit-host`):** Add environment variable `VITE_API_URL` set to your Render API URL (no trailing slash, e.g., `https://turfsplit-api.onrender.com`) and redeploy production.

---

## Troubleshooting on Windows

- **`npm.ps1 cannot be loaded because running scripts is disabled`:** Run `npm.cmd` instead of `npm`.
- **Port 8000 or 5173 already in use:** Stop the previous terminal/process or pass a different `--port`.
- **Forgot demo password / want a clean database:** Delete `turfsplit.db` (and `-wal` / `-shm` files if present) and restart the backend — it recreates and re-seeds cleanly.
- **Session cookie not saved:** Use `http://localhost:5173` consistently (not mixing `localhost` and `127.0.0.1`) and keep `COOKIE_SECURE=false` for local HTTP development.
