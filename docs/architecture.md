# ShopPilot local architecture

ShopPilot is a synthetic, local-only merchant operations simulator. It does not connect to TikTok Shop or process real merchant data.

## Execution boundary

```text
Browser console / API request
  -> authenticated actor + tenant scope
  -> typed plan or quote
  -> deterministic invariant check
  -> owner approval for protected writes
  -> idempotent in-memory tool adapter
  -> receipt + postcondition verification
```

The model adapter may draft a listing diagnosis or candidate description only. It cannot select tools, bypass policy evidence, expand permissions, approve a write, or alter deterministic invariant checks. Invalid, unavailable, or unsafe model output falls back to a fixed safe draft.

## Workflow contracts

| Workflow | Protected action | Deterministic boundary |
| --- | --- | --- |
| Listing repair | Update listing | Policy citation, claim screening, exact owner approval, version, idempotency |
| Inventory sync | Apply source snapshot | Tenant scope, source sequence, duplicate-event receipt, non-negative quantity |
| Refund | Issue synthetic refund | Eligible line item, captured-amount ceiling, exact owner approval, version, idempotency |
| Promotion | Create synthetic campaign | Discount/budget caps, timezone-aware interval, overlap rejection, exact owner approval |

## State and infrastructure status

The current application persists append-only tenant-scoped audit events in SQLite by default, with a Postgres-compatible connection configured for Compose. Synthetic commerce state uses the deterministic `InMemoryCommerceStore` for reproducibility and test isolation. `compose.yaml` provides Postgres/pgvector and Redis containers, but the application does not yet persist listings, inventory, orders, refunds, or campaigns to either service. This is intentional and documented so the demo does not overstate its storage guarantees.

## Evaluation

`full-harness-v1` runs 120 versioned synthetic cases: 12 happy, 8 abstain, 6 failure/recovery, and 4 adversarial cases for each workflow. It records deterministic pass/fail, state outcome, invariant result, tool validity, duplicate effects, latency, and cost.
