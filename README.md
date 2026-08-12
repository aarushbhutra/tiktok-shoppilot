# ShopPilot

ShopPilot is a local-first, transaction-safe merchant-operations agent simulator for Singapore. It uses synthetic, multi-tenant shop data and intentionally does not connect to a TikTok Shop account.

## Current milestone

The local simulator supports all four protected workflows: listing repair, inventory reconciliation, refund approval, and promotion setup. Every consequential write uses tenant scope, deterministic invariants, exact-plan approval where required, optimistic version checks or source ordering, idempotency, and a receipt.

The full deterministic benchmark has 120 cases (30 per workflow) and runs without paid model calls. The browser console exposes each workflow locally. Persistence is deliberately in-memory for this local simulator revision; the Compose Postgres/Redis services are available as the next persistence milestone, not claimed as the current system of record.

## Local setup

1. Copy `.env.example` to `.env` and keep `OPENROUTER_API_KEY` private.
2. Use Python 3.12. Install the project and development dependencies:

   ```powershell
   C:\path\to\python3.12\python.exe -m pip install -e ".[dev]"
   ```

3. Run the API locally:

   ```powershell
   C:\path\to\python3.12\python.exe -m uvicorn services.api.app.main:app --reload --port 8000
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
   C:\path\to\python3.12\python.exe -m pytest
   ```

   Obtain an engineer dev token via `POST /v1/dev/tokens`, then call `POST /v1/evals` with `{ "suite": "full-harness-v1", "configuration": "full_harness" }`.

Docker Compose provisions the intended Postgres/pgvector and Redis services once Docker Desktop is available:

```powershell
docker compose up --build
```

No deployment is configured or performed in this milestone.

See [architecture](docs/architecture.md), [local runbook](docs/local-runbook.md), and [threat model](docs/threat-model.md) for the local safety contracts and verification flow.
