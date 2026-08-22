# Local release readiness postmortem

## What changed

Inventory sync, refund escalation, and promotion setup now share the listing workflow's typed, tool-free LangGraph planning and deterministic verification boundary. Their safe APIs return the verified agent plan and versioned Singapore evidence alongside the existing typed action contract.

The deterministic corpus now includes inventory, refund, and promotion evidence. Compose enables `pgvector`; API startup seeds and nearest-neighbor queries the same deterministic vectors, while `scripts/compose_rehearsal.py` independently verifies the extension and seeded corpus.

Audit and persisted run snapshots now expire after 30 days by default. `GET /v1/observability/summary` reports tenant-scoped audit state, current trace count, and retention configuration. Local traces remain process-lifetime only and are redacted.

## What is verified

- Focused Python 3.12 tests cover every expanded graph path, evidence response, protected API, audit/run persistence, and retention startup.
- The deterministic full benchmark reports 120/120 passes locally.
- Ruff passes on backend packages and services.

## What remains blocked

Docker Desktop does not expose `//./pipe/docker_engine` on this host, so the full Compose start and pgvector probe cannot be executed. A fresh local clone does pass `docker compose config --quiet`; the missing daemon blocks only the containerized portion. Commit `8ba9c8c` was pushed to `origin/main`. The Docker limitation is an environmental blocker, not a waived product gate.

## Follow-up when the host is unblocked

1. Start Docker Desktop, run `docker compose up --build`, then `python scripts/compose_rehearsal.py`.
2. Record the command output in this scorecard and run the read-throughput smoke against the running API.
3. Re-run the clean-clone Compose rehearsal before treating the local release as ready.
