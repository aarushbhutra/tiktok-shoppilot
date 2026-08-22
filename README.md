# ShopPilot

ShopPilot is a local-first, transaction-safe merchant-operations agent simulator for Singapore. It uses synthetic, multi-tenant shop data and intentionally does not connect to a TikTok Shop account.

> **Status:** local-only simulator. GitHub Actions verifies the Python checks, web type-check/build, and Windows accessibility smoke on every pull request and push to `main`.

## Current milestone

The local simulator supports all four protected workflows: listing repair, inventory reconciliation, refund approval, and promotion setup. Each workflow now uses the same typed, tool-free plan/verify graph and versioned Singapore evidence before a safe API can execute. Every consequential write uses tenant scope, deterministic invariants, exact-plan approval where required, optimistic version checks or source ordering, idempotency, and a receipt.

The full deterministic benchmark has 120 cases (30 per workflow) and runs without paid model calls. The browser console exposes each workflow locally. Audit traces persist locally in SQLite by default. Set `SHOPPILOT_COMMERCE_DATABASE_URL` to use the SQLModel commerce store; Compose wires both stores to Postgres. The in-memory store remains the default direct-run mode for reproducible simulator runs.

## Local setup

1. Copy `.env.example` to `.env` and keep `OPENROUTER_API_KEY` private.
2. Use Python 3.12. Create and activate a virtual environment, then install the project and development dependencies:

   ```powershell
   python --version
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   python -m pip install -e ".[dev]"
   ```

   Confirm that `python --version` reports Python 3.12 before continuing.

3. Run the API locally:

   ```powershell
   python -m uvicorn services.api.app.main:app --reload --port 8000
   ```

4. In a second terminal, run the operator console:

   ```powershell
   Set-Location apps\web
   npm install
   npm run dev
   ```

   Open `http://localhost:3000`.

5. Run the test suite and full benchmark:

   ```powershell
   python -m ruff check .
   python -m pytest
   ```

   Obtain an engineer dev token via `POST /v1/dev/tokens`, then call `POST /v1/evals` with `{ "suite": "full-harness-v1", "configuration": "full_harness" }`.

6. Run the browser accessibility smoke (it starts the local API and console):

   ```powershell
   Set-Location apps\web
   npm run test:e2e
   ```

7. With the local API running, measure the read-throughput gate:

   ```powershell
   python scripts\read_rps_smoke.py --requests 500 --concurrency 25
   ```

Docker Compose provisions the intended Postgres/pgvector and Redis services once Docker Desktop is available:

```powershell
docker compose up --build
```

With the stack running, prove API health, pgvector evidence seeding, and the deterministic 120-case suite:

```powershell
python scripts\compose_rehearsal.py
```

Audit events and persisted runs use a 30-day local retention period by default; set `SHOPPILOT_RETENTION_DAYS` in `.env` to change it. `GET /v1/observability/summary` provides the tenant-scoped local audit/trace view.

No deployment is configured or performed in this milestone.

## Contributing and project automation

See [CONTRIBUTING.md](CONTRIBUTING.md) for the contribution process, required local checks, and safety requirements. Pull requests run the same Python and web checks locally described above, plus a Windows Playwright accessibility smoke. Dependency update pull requests are managed through [Dependabot](.github/dependabot.yml).

See [architecture](docs/architecture.md), [local runbook](docs/local-runbook.md), and [threat model](docs/threat-model.md) for the local safety contracts and verification flow.
