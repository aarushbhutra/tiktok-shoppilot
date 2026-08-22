# Local runbook

## Start

1. Copy `.env.example` to `.env`.
2. Keep `OPENROUTER_ENABLED=false` for a deterministic, zero-cost demo. Set it to `true` only when testing the listing-draft adapter with a valid local key.
3. Start the API on port 8000 and the Next console on port 3000 as described in the README.

## Demonstrate the four workflows

1. Listing: select a rejected listing, inspect evidence, approve the exact plan, optionally arm the timeout simulation, and confirm the idempotent receipt.
2. Inventory: select **Reconcile inventory event** and confirm the applied quantity message.
3. Refund: select **Prepare refund approval**, inspect the captured amount and scope, then approve the exact plan.
4. Promotion: select **Prepare campaign approval**, inspect discount, budget, and schedule, then approve the exact plan.

## Verification commands

```powershell
& .\.venv\Scripts\python.exe -m ruff check .
& .\.venv\Scripts\python.exe -m pytest
Set-Location apps\web
& 'C:\Program Files\nodejs\node.exe' .\node_modules\typescript\bin\tsc --noEmit
& 'C:\Program Files\nodejs\node.exe' .\node_modules\next\dist\bin\next build
```

## Compose and clean-clone rehearsal

When Docker Desktop is available, start the stack and run the deterministic Compose probe:

```powershell
docker compose up --build -d
& .\.venv\Scripts\python.exe scripts\compose_rehearsal.py
docker compose down
```

For the clean-clone check, clone the published `main` branch into an empty temporary directory, copy only `.env.example` to `.env`, create its Python 3.12 environment and web dependencies, then run the same three Compose commands. The probe proves API health, pgvector extension and evidence seeding, and the 120-case suite without a paid model call.

## Common local issues

- If the console cannot load, set `SHOPPILOT_CORS_ORIGINS=http://localhost:3000` in `.env` and restart the API.
- If Docker Desktop is unavailable, run the API directly; persistence is in-memory in this revision.
- If OpenRouter is unavailable or returns unsafe JSON, listing planning falls back to the deterministic safe draft. No write is attempted without an owner approval.
