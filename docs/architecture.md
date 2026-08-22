# ShopPilot local architecture

ShopPilot is a synthetic, local-only merchant operations simulator. It does not connect to TikTok Shop or process real merchant data.

## Execution boundary

```text
Browser console / API request
  -> authenticated actor + tenant scope
  -> typed LangGraph plan -> deterministic verifier
  -> deterministic invariant check
  -> owner approval for protected writes
  -> idempotent in-memory tool adapter
  -> receipt + postcondition verification
```

The listing-repair planning path is a typed LangGraph with only two pre-approval nodes: `plan` then `verify`. Each run uses its ID as the LangGraph checkpoint thread ID, retaining inspectable planning checkpoints during the local process; the SQL run snapshot preserves the approval boundary across a process restart. The graph is deliberately tool-free; commerce tools remain outside it and are only callable after the verifier and an exact owner approval. The model adapter may draft a listing diagnosis or candidate description only. It cannot select tools, bypass policy evidence, expand permissions, approve a write, or alter deterministic invariant checks. Invalid, unavailable, or unsafe model output falls back to a fixed safe draft.

## Workflow contracts

| Workflow | Protected action | Deterministic boundary |
| --- | --- | --- |
| Listing repair | Update listing | Policy citation, claim screening, exact owner approval, version, idempotency |
| Inventory sync | Apply source snapshot | Tenant scope, source sequence, duplicate-event receipt, non-negative quantity |
| Refund | Issue synthetic refund | Eligible line item, captured-amount ceiling, exact owner approval, version, idempotency |
| Promotion | Create synthetic campaign | Discount/budget caps, timezone-aware interval, overlap rejection, exact owner approval |

## Retrieval, state, and infrastructure status

The local corpus is versioned under `fixtures/policies/` for listing, inventory, refund, and promotion operations. Every protected workflow uses the same deterministic hybrid baseline: BM25 lexical candidates plus local hashed semantic vectors, followed by a balanced rerank. This keeps retrieval reproducible and avoids embedding-provider cost during evaluation; the API returns citation ID, policy version, market, effective date, and retrieval time. Compose enables pgvector and validates the same corpus by seeding `retrieval_evidence_vectors` and issuing a nearest-neighbor query at API startup.

The current application persists append-only tenant-scoped audit events and typed agent-run snapshots in SQLite by default, with a Postgres-compatible connection configured for Compose. A verified run can therefore be reloaded after a local API restart before an owner approves it. Synthetic commerce state uses the deterministic `InMemoryCommerceStore` by default for reproducibility and test isolation. `SqlCommerceStore` persists listings, inventory, orders, receipts, and campaigns as SQLModel documents when `SHOPPILOT_COMMERCE_DATABASE_URL` is supplied; Compose supplies that Postgres URL. Docker validation remains pending local Docker access.

## Local observability

The API creates in-memory OpenTelemetry spans for `http.request`, policy retrieval, agent planning, enabled OpenRouter model generation, deterministic verification, and protected writes. `GET /v1/traces` exposes only redacted local span names and operational attributes—never prompts, listing content, credentials, or customer data. `GET /v1/observability/summary` supplies a tenant-scoped local dashboard of audit status, trace volume, and the configured retention period. Audit events and persisted runs are pruned at startup after 30 days by default; traces are process-lifetime only.

## Offline replay and runtime coordination

The local replay fixture contains only pre-validated synthetic listing drafts. If OpenRouter is unavailable for that known demo input, the planner uses the recorded draft before its generic deterministic fallback. Redis is optional: when enabled by Compose it stores only short-lived fault flags and token-checked per-run execution locks. If Redis is unavailable, the application automatically uses the equivalent in-memory coordination store. Losing Redis cannot lose approvals, audit history, entity state, receipts, or idempotency records.

## Evaluation

`full-harness-v1` runs 120 versioned synthetic cases: 12 happy, 8 abstain, 6 failure/recovery, and 4 adversarial cases for each workflow. It records deterministic pass/fail, state outcome, invariant result, tool validity, duplicate effects, latency, and cost.

The regression suite includes property-based generated checks for refund ceilings and duplicate inventory delivery, in addition to focused API, persistence, graph, retrieval, and trace tests. Local capacity tests enforce the current read and planning gates: 100 inventory reads in one second and 20 concurrent pre-approval listing runs in under eight seconds. An in-process HTTP smoke also sends 20 concurrent planning requests and races two approval requests for the same run, verifying that exactly one protected write succeeds. Benchmark ambiguous cases exercise the real missing-target validation boundary for each workflow rather than counting as unconditional passes.
