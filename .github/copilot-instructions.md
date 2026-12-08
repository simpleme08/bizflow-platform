# BizFlow Copilot Instructions

BizFlow is a Django 5.2 HRIS for Philippine organizations. Read README.md first, then the relevant guides under docs/ before making changes. The repository includes multi-tenant organizations and memberships, RBAC, employee lifecycle, scheduling, timekeeping, attendance, leave, payroll, ESS, HR operations, ATS, onboarding, performance, benefits, reporting, SaaS billing, and Render deployment configuration.

## Architecture and conventions
- Follow the existing Django app, model, view, URL, template, API, migration, and test conventions. Inspect nearby code before adding abstractions.
- Hosted/shared environments use PostgreSQL; SQLite is for local evaluation. Do not assume SQLite-only behavior is sufficient for migrations or concurrency.
- Treat organization membership and permission checks as first-class. Scope every sensitive queryset, detail endpoint, mutation, and export to the active organization and enforce permissions server-side.
- Preserve existing authentication, session, CSRF, audit, and approval controls.
- Keep business rules and state transitions in the server-side domain layer; do not rely on client-side checks.

## Sensitive workflows
Payroll, compensation, employee relations, identity, attendance, and leave contain confidential data. Apply least privilege, tenant isolation, separation of duties, safe exports, and auditable state changes. Employee Relations notes and evidence must not leak through generic admin, broad APIs, logs, or exports. Payroll summaries and derived metrics are also permission-gated data.

## Workflow
1. State the outcome and acceptance criteria.
2. Inspect relevant code, docs, tests, migrations, and CI workflow.
3. Identify affected roles, tenants, data flows, integrations, and failure modes.
4. Implement the smallest safe change and add regression tests.
5. Run appropriate checks; report exact commands and outcomes.
6. Review the final diff and list remaining risks or blocked verification.

## Common local checks
```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```
Use the repository's documented setup in README.md and docs/SETUP.md. Do not invent formatter/linter commands; inspect CI and docs first. For database-sensitive work, validate migrations against PostgreSQL in CI or an isolated test environment where available.

## Guardrails
- Never commit secrets, credentials, tokens, real employee data, production dumps, or private keys.
- Never ask for secrets in chat or print environment values.
- Never run demo seeding against production or real HR data.
- Do not run destructive migrations, production data changes, deploys, or secret/permission changes without explicit authorization.
- Do not merge feature branches wholesale or change unrelated files.
- A passing test suite does not prove production readiness. Keep staging and production separate.
- Never claim code, tests, deployment, or runtime state was verified unless it actually was.

Follow the root AGENTS.md for the full BizFlow operating rules. Path-specific instructions under .github/instructions apply in addition to this file.
