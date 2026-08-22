# Local release scorecard

Status date: 2026-08-22 (Asia/Singapore).

| Gate | Evidence | Status |
| --- | --- | --- |
| Deterministic benchmark | `full-harness-v1`: 120 cases, 120 passed, zero critical invariant violations and duplicate effects | Pass |
| Typed planning and evidence | Listing, inventory, refund, and promotion each run the tool-free plan/verify graph with versioned Singapore citations | Pass |
| Local safety regression | Python 3.12 focused graph, retrieval, API, persistence, and retention tests | Pass |
| Lint | `python -m ruff check packages services` | Pass |
| pgvector Compose validation | `scripts/compose_rehearsal.py` checks `vector`, seeded evidence, health, and the 120-case benchmark | Ready; blocked by Docker daemon |
| Clean-clone Compose rehearsal | Fresh local clone at `8ba9c8c`; `docker compose config --quiet` passes | Compose start blocked by Docker daemon |
| Remote publish | `8ba9c8c` pushed to `origin/main` | Pass |

The launch metrics requiring a running Compose stack—container health, pgvector query, 20-run concurrency, and 100 read requests/sec—are not claimed as passed until the daemon is available.
