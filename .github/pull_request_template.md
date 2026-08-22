## Summary

<!-- What changed, and why? -->

## Safety and behavior

- [ ] I identified the affected workflow, tenant boundary, and invariant.
- [ ] Any consequential action remains bound to a verified plan, capability scope, and exact approval where required.
- [ ] Write behavior includes versioning, idempotency, receipts, postconditions, and recovery or escalation.
- [ ] I did not add real merchant data, PII, credentials, or production integration.

## Verification

- [ ] `python -m ruff check .`
- [ ] `python -m pytest`
- [ ] `npm run check --prefix apps/web`
- [ ] `npm run build --prefix apps/web`
- [ ] `npm run test:e2e --prefix apps/web` (when the console changes)

## Evidence

<!-- Link the test/evaluation case, screenshots, trace, or explain why none is needed. -->
