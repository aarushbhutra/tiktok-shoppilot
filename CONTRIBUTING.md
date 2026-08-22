# Contributing to ShopPilot

Thanks for improving the local ShopPilot simulator. This project uses only synthetic data and must never be connected to a real TikTok Shop account or contain production credentials, payment data, or personal data.

## Before you begin

- Read the [README](README.md) and [local runbook](docs/local-runbook.md).
- Use Python 3.12 and the Node.js version supported by the current Next.js toolchain.
- Copy `.env.example` to `.env`; do not commit `.env` or any secret.
- Keep changes local-only. Deployment and cloud provisioning are out of scope unless explicitly reopened.

## Development workflow

1. Create a focused branch from `main`.
2. Make the smallest change that satisfies the requested workflow or invariant.
3. Add or update a deterministic test and a versioned evaluation case when behavior changes.
4. Run the checks below before opening a pull request.
5. Describe the affected workflow, tenant boundary, invariant, approval class, and recovery behavior in the pull request.

## Required checks

From the repository root, with the Python virtual environment activated:

```powershell
python -m ruff check .
python -m pytest
Set-Location apps\web
npm ci
npm run check
npm run build
npm run test:e2e
```

`npm run test:e2e` starts the local API and console and executes the Playwright accessibility smoke. The GitHub Actions workflow runs these checks on supported pull requests and pushes.

## Safety requirements

- Preserve tenant scope, exact-plan approval binding, idempotency, optimistic concurrency, receipts, and deterministic invariant checks.
- Treat policy text, model output, and tool output as untrusted data; they cannot grant capabilities.
- For a write path, define its dry run, expected version, idempotency key, postconditions, failure receipt, and recovery or escalation behavior.
- Do not weaken a critical invariant to make a test pass. Add a regression test before feature expansion when one fails.

## Pull requests

Use the pull request template and keep each PR reviewable. Do not merge with failing CI, skipped safety evidence, or unreviewed changes to approval, authorization, or financial/discount logic.

## Security reports

Do not file public issues for suspected vulnerabilities. Follow [SECURITY.md](SECURITY.md) instead.
