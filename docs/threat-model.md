# Local threat model

## Assets and trust boundaries

- Synthetic tenant data, plans, receipts, and local dev JWTs are protected by tenant checks and role checks.
- `.env` is local-only and ignored by Git. It may hold an OpenRouter key and must never be logged or committed.
- Policy passages, operator requests, and model output are untrusted inputs.

## Primary controls

| Threat | Control |
| --- | --- |
| Cross-tenant read or write | Tenant ID is bound to the JWT actor and checked by the store. |
| Unauthorized financial or discount action | Only `owner` can approve a refund or promotion; the approval hash is exact. |
| Duplicate or lost write response | Idempotency receipts are replayed; listing timeout recovery reconciles rather than blindly retries. |
| Stale inventory overwrite | Source sequence must advance; older snapshots are recorded as stale. |
| Unsafe model instruction | The model has a bounded drafting role; deterministic checks own tools, policy claims, and approval. |
| Overspend or unsuitable promotion | Request model caps plus campaign overlap and timezone checks fail safely. |
| Excess refund | Captured amount and one-line-item-only invariants fail before the write. |

## Residual risks and local-only constraints

- Dev JWT issuance is intentionally open in the local simulator and must not be exposed publicly.
- Commerce state is in-memory by default and clears on restart. It can use the SQLModel commerce adapter when a local database URL is configured; Docker/Postgres validation remains pending. Append-only local audit traces persist in SQLite.
- Full provider observability, durable audit retention, and performance/load gates remain release work. The UI and docs label all data as synthetic and the project is not deployed.
