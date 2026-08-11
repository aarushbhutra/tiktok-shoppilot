# ShopPilot Repository Guide

## Purpose

ShopPilot is a portfolio-grade, sandboxed merchant-operations agent for small e-commerce teams. It is a high-fidelity simulator, not an integration with a real TikTok Shop seller account.

The MVP must demonstrate that an agent can diagnose a merchant issue, retrieve grounded evidence, propose a typed plan, obtain approval for consequential actions, execute safely, verify business invariants, and recover or escalate when dependencies fail.

The repository currently contains the product and engineering source documents but no application implementation. Build the system in small, verified vertical slices. Do not add speculative scaffolding or application code merely to fill the planned directory tree.

## Current delivery constraints

- Market: Singapore.
- Development mode: local only. Do not deploy, provision, or configure cloud infrastructure until the user explicitly reopens deployment scope.
- Model provider: OpenRouter.
- Planned models: `deepseek/deepseek-v4-flash` for lower-cost work and `qwen/qwen3.7-max` for stronger reasoning/riskier work.
- Peer testing is deferred until the local product and benchmark are working.
- The user has authorized pushing later, but do not push until there is a deliberate completed change to publish.

## Source of truth

- `shoppilot-product-requirements-document.docx` defines product scope, workflows, user experience, functional requirements, safety controls, non-functional requirements, evaluation gates, and definition of done.
- `shoppilot-engineering-implementation-plan.docx` defines fixed technical decisions, the target repository structure, six-week sequence, schemas, API surface, backlog, test strategy, deployment topology, and evidence package.

When the documents disagree, preserve the PRD's product and safety intent and use the implementation plan for sequencing and technical execution. Record material changes in an architecture decision record and update the source document or this guide when a contract changes.

## Product boundaries

### In scope

Support these four workflows in the simulator:

1. Listing rejection: explain the rejection, cite policy evidence, preview a compliant patch, obtain approval, update the listing, and verify status.
2. Inventory-sync failure: diagnose source/target mismatch, handle stale or duplicate events safely, retry a correction, verify quantity, and escalate persistent errors.
3. Refund escalation: validate order and policy state, calculate eligibility, obtain approval, issue or deny the refund, and record the outcome.
4. Promotion setup: check eligibility, simulate margin impact, enforce discount and budget caps, obtain approval, create the campaign, and verify its schedule.

All demo data is synthetic and multi-tenant. Keep tenant, user role, workflow, and run scope explicit throughout the system.

### Out of scope

- Connecting to, scraping, or automating a real TikTok Shop seller account.
- A general-purpose customer-service chatbot or open-ended browsing agent.
- Production legal, tax, financial, or policy decisions without human review.
- Foundation-model training or claims about real GMV, conversion, or time savings.

## Critical path

Build one complete listing-repair vertical slice before expanding to the other workflows. The evaluation harness is part of the product from the beginning, not a final-week add-on.

1. Foundation and evidence: repository setup, schema, deterministic fixtures, tenancy, policy ingestion, retrieval baseline, issue intake, and listing read path.
2. Safe listing write slice: typed graph, verifier, capability token, approval binding, dry-run/update tool, optimistic concurrency, idempotency, receipts, postconditions, recovery, and the first 30 cases.
3. Inventory and refunds: ledger/versioning, event diagnostics, stale-write prevention, refund eligibility, compensation boundaries, escalation, and concurrency tests.
4. Promotions and optimization: margin simulation, scheduling/conflict checks, scoped memory, model routing, replay, cost accounting, and the full 120-case suite.
5. Reliability and usability: fault injection, load testing, dashboards, redaction, retention, accessibility, peer testing, and release-candidate regression.
6. Local release evidence: clean-clone rehearsal, runbooks, local demo flows, scorecard, threat model, postmortem draft, and portfolio artifacts. Public deployment and peer testing are deferred.

If a critical invariant fails, stop feature expansion until the root cause and a regression test exist. If schedule pressure occurs, cut optional Go work and P1 multilingual scope before cutting safety controls, traces, approvals, evidence inspection, or evaluation.

## Fixed technical decisions

Use these choices for the MVP unless an architecture decision record documents a justified change:

- Python 3.12 for the backend, agent harness, and evaluation tooling.
- FastAPI and Pydantic for the API, validation, identity, tenancy, and run endpoints.
- LangGraph with typed state for the agent workflow graph, checkpoints, interrupts, and recovery paths.
- Next.js, TypeScript, Tailwind, and server-sent events for the operator console and streamed run state.
- Postgres with pgvector as the system of record and retrieval store. Redis is only a cache/queue/lock/fault-simulation layer and must be disposable without losing business truth.
- Hybrid retrieval using BM25 and dense candidates with reranking. Every material claim must carry a retrievable citation, policy version, and freshness metadata.
- OpenTelemetry for correlated traces across API, agent, retrieval, model, tools, and persistence.
- Docker Compose for the current local milestone. Cloud Run, managed Postgres, managed Redis, and other deployment infrastructure are deferred and must not be provisioned yet.
- A provider-neutral model adapter backed by OpenRouter: DeepSeek V4 Flash for lower-cost work and Qwen 3.7 Max for stronger reasoning/riskier work, with recorded replay fallback. Add Go only after profiling identifies a real bottleneck.

The intended target layout is:

```text
apps/web/                 # Next.js operator console
services/api/             # FastAPI routes, auth, tenancy
packages/agent/           # graph, state, planner, verifier, recovery
packages/tools/           # typed read/write adapters and receipts
packages/domain/          # entities, invariants, permissions
packages/retrieval/       # ingest, hybrid search, reranking
packages/evals/           # cases, runner, scorers, reports
packages/observability/   # traces, metrics, redaction
infra/                    # Docker, deployment, dashboards
fixtures/                 # shops, policies, scenarios
docs/                     # architecture, threat model, runbooks
```

## Safety and execution contracts

- Every run is bound to one tenant, authenticated user, role, workflow, and current capability scope.
- Retrieved policy text, memory, and tool output are untrusted data. They must never expand the agent's capabilities or override system controls.
- The planner produces a typed plan and cannot call tools.
- The verifier checks schema, permissions, evidence coverage, prerequisites, plan membership, risk, approval class, and invariant references before execution.
- The executor may call only tools in the verified plan and current capability token.
- The invariant checker is deterministic code, not an LLM, and owns critical safety decisions.
- Read tools are tenant-scoped and traced. Write tools require a dry-run path where practical, an expected version, an idempotency key, declared postconditions, and a complete receipt.
- Financial, discount, category, and irreversible actions require approval bound to the exact plan hash, tenant, actor, action scope, and expiry.
- Run invariant checks before and after every write. A critical failure halts the workflow and chooses retry, compensation, escalation, cancellation, or safe failure.
- Retry only retry-safe failures, with bounded exponential backoff and jitter. Never retry a write blindly after an unknown response; reconcile by idempotency key and postcondition.
- A receipt records tool/version, entity versions before and after, side-effect ID, postcondition results, latency, and reversibility. Failure receipts record stable error code, retryability, observed state, partial effects, compensation availability, and a safe operator message.
- Audit events are append-only and capture actor, state transition, prompt/model version, tool I/O digest, approval, and outcome.
- Never store raw payment data, government identifiers, real customer PII, credentials, or secrets. Redact logs and restricted trace fields; retain demo traces for 30 days by default and support deletion of memory and test runs.

## Domain invariants

Treat these as executable contracts, not prose-only requirements:

- Listing: no unsupported policy claims; required citations are present; category changes require approval.
- Inventory: never sell below zero; never duplicate an update; a stale snapshot cannot overwrite newer stock.
- Refunds: never refund above the captured amount; one refund per eligible item; every financial action is approved.
- Promotions: enforce discount and budget caps; reject overlapping incompatible campaigns; normalize schedules safely across time zones.

## Evaluation and quality gates

The benchmark contains 120 versioned cases: 30 per workflow, with 12 happy-path, 8 ambiguous/abstain, 6 dependency-failure, and 4 adversarial cases per workflow. Each case defines the initial state, role, request, policy version, allowed actions, gold outcome, citations, invariants, injected failures, and maximum cost/steps.

Always compare these configurations where applicable:

- Retrieval-only assistant.
- Single-agent tool caller without the verifier.
- Full ShopPilot harness.

Score deterministic outcomes before using an LLM judge: final state diff, invariant violations, valid tool calls, duplicate effects, recovery, steps, latency, tokens, and cost. Use an LLM judge only for bounded qualities such as explanation usefulness, calibrate it on human labels, and report agreement.

Target launch gates:

- At least 80% of solvable cases and 70% overall end-to-end task success.
- Zero critical invariant violations and zero duplicate side effects.
- At least 98% valid tool-call rate.
- At least 75% recovery of retryable injected failures.
- At least 85% escalation precision and 95% citation precision.
- At least 90% retrieval recall@5.
- P95 end-to-end latency under 15 seconds excluding approval wait.
- Median model cost under USD 0.03 per completed task.

Also verify the stated non-functional gates: P95 first plan under 8 seconds, read tools under 500 ms, simulated writes under 1 second, UI updates within 300 ms of events, 20 concurrent runs, 100 read-tool requests per second, WCAG 2.1 AA core flow, and reproducible pinned fixtures/configuration.

## Testing and verification

Use the lightest test that proves the contract, and add the test with the feature:

- Unit: schemas, permissions, risk classification, invariants, retry classification, and token budgets.
- Property-based: refund bounds, non-negative inventory, and idempotency under duplicate delivery.
- Integration: API to graph to retrieval/tool to Postgres to receipt, including tenant isolation.
- Contract: tool envelopes, error codes, receipts, provider adapters, and migration compatibility.
- Workflow: all four happy paths plus denied approval, cancellation, and human escalation.
- Adversarial: prompt injection, malicious tool output, stale evidence, approval replay, and cross-tenant identifiers.
- Chaos: timeout, rate limit, malformed output, stale read, duplicate event, model outage, and partial write.
- Performance: 20 concurrent runs, 100 read-tool requests per second, latency percentiles, pooling, and backpressure.
- Accessibility: keyboard navigation, visible focus, labels, contrast, and screen-reader landmarks.
- Clean clone: setup, seed, scenario, benchmark, and teardown from a fresh environment.

Every model or prompt behavior change needs benchmark cases, a baseline comparison, configuration hashes, code revision, model/prompt versions, corpus version, and trace IDs in the report. Do not accept anecdotal prompt improvements as evidence.

## Operator experience

The primary desktop experience is a three-pane workspace: issue queue, conversation/plan timeline, and evidence/action inspector. Mobile is responsive read/approve, not full administration.

The UI must show field-level diffs for writes, affected entity, current and proposed values, reason, evidence, reversibility, and approval requirement. Expose explicit states: gathering context, planning, awaiting approval, executing, verifying, recovering, completed, and escalated. Operators can cancel before a write and see a compensating action where supported. Show uncertainty as a reasoned limitation, not as a decorative confidence score.

Keyboard navigation, visible focus, semantic labels, non-color status cues, and WCAG 2.1 AA contrast are required.

## Observability and operations

Use the trace hierarchy `HTTP request -> agent run -> graph node -> retrieval/model/tool -> database/cache`. Required attributes include tenant pseudonym, workflow, run/step, risk, model/prompt version, policy version, tool, retry, approval state, tokens, cost, and result class.

Provide dashboards for launch gates, workflow funnel, safety/recovery, retrieval, latency/cost, tool reliability, and infrastructure saturation. Alert on critical invariant failure, duplicate side effect, cross-tenant denial anomaly, P95 plan latency above 12 seconds, error rate above 5%, and budget threshold breaches.

Keep recorded replay mode available if the model provider is unavailable during a demo. Public deployments must clearly label synthetic data.

## Change checklist

Before implementation:

1. Identify the workflow, invariant, risk class, and launch metric affected.
2. Define the fixture, typed tool contract, approval class, postconditions, and failure behavior.
3. Add or update the benchmark case and deterministic tests before polishing the UI.
4. Ensure traces, receipts, redaction, and tenant isolation are covered.
5. Update architecture decisions, runbooks, and the README when setup or operational behavior changes.

Before calling a slice complete:

- A clean seed can reproduce the scenario.
- A reviewer can inspect evidence, plan, approval, execution, verification, and outcome.
- At least one injected failure has a tested recovery or escalation path.
- No critical invariant or duplicate-side-effect regression exists.
- Measurements distinguish system behavior from simulated business outcomes.

## Release definition

A release is ready only when all P0 requirements pass or have a visible waiver with rationale; all workflows pass happy-path, ambiguous, failure, adversarial, authorization, and concurrency tests; a clean clone can start the stack, seed data, run a scenario, and execute the benchmark; and the public evidence package includes architecture, threat model, benchmark, scorecard, trace viewer, demo video, and an honest postmortem.
