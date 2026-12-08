# Aptos Promotion & Pricing Engine (Problem P3)

A deterministic, low-latency promotion and pricing engine with best-price stacking, atomic rule-set versioning, exact-sum discount allocation, and distributed once-per-30-days redemption control.

## Stack
- **Backend**: Python 3.12, FastAPI, `orjson`, SQLAlchemy 2.0, Alembic
- **Database & Coordination**: PostgreSQL 16, Redis 7
- **Frontend**: React 18, Vite, Tailwind CSS
- **Testing & Load**: Pytest, Hypothesis, Locust, standalone `harness/`
- **Deployment & CI**: Docker Compose, Nginx, GitHub Actions

## Quickstart (Local)
```powershell
# Backend tests (40 golden carts, Hypothesis, determinism, concurrency, replay, simulation)
cd backend
.\.venv\Scripts\pytest tests -v

# Engine benchmark (500 active rules, 30-line carts)
.\.venv\Scripts\python benchmark_engine.py

# Frontend build
cd ..\frontend
npm install
npm run build
```

## Docker Compose (Multi-Replica + Postgres + Redis + Nginx)
```bash
docker compose up --build -d
```
- API & Nginx LB: `http://localhost:8080`
- Frontend UI: `http://localhost:5173`

## Admin Authentication
Rule creation, publishing, and draft simulations require `X-Admin-Key: aptos-admin-secret` (configurable via `ADMIN_API_KEY`).
