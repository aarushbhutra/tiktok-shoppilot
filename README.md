# ShopPilot

ShopPilot is a local-first, transaction-safe merchant-operations agent simulator for Singapore. It uses synthetic, multi-tenant shop data and intentionally does not connect to a TikTok Shop account.

## Current milestone

The first vertical slice handles a rejected listing: it gathers versioned policy evidence, creates a typed repair plan, requires approval for the listing write, enforces deterministic invariants, records an audit trail, and verifies the result. The benchmark and failure-recovery path are implemented alongside the slice.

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

4. Run the test suite:

   ```powershell
   C:\path\to\python3.12\python.exe -m pytest
   ```

Docker Compose provisions the intended Postgres/pgvector and Redis services once Docker Desktop is available:

```powershell
docker compose up --build
```

No deployment is configured or performed in this milestone.
