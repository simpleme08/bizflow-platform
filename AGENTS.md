# BizFlow — Agent Operating Rules

## Mission
Build and maintain BizFlow HRIS: a Django-based, Philippine-focused, multi-tenant HRIS for small and mid-sized organizations. Core domains include employee records and lifecycle, scheduling, timekeeping, attendance, leave, payroll, ESS, HR operations, recruiting, onboarding, performance, benefits, reporting, and SaaS billing.

## How to work
1. Understand the requested user outcome and constraints before editing.
2. Inspect the relevant implementation, tests, docs, and existing conventions first. Do not infer repository structure or runtime state.
3. Make the smallest coherent change. Avoid unrelated refactors and broad feature-branch merges.
4. Define acceptance criteria and cover success, failure, permission-denied, tenant-boundary, and relevant edge cases.
5. Run only tests and checks that the available environment supports. Record exact commands and observed results.
6. Review the diff for correctness, security, maintainability, and unintended scope before handing off.

## High-risk BizFlow domains
Treat HR records, employee relations, attendance, leave, payroll, compensation, identity, and tenant membership as sensitive. Enforce authorization and organization scope on the server for every request and export. Never rely on hidden UI controls as access control. Preserve auditability and data integrity. Separate maker/checker or other approval duties where the existing business rules require it.

## Security and privacy
- Never commit or print secrets, credentials, tokens, private keys, session cookies, real employee data, or production database dumps.
- Do not ask the user to paste secrets into chat. Use environment variable names and redacted examples only.
- Validate and authorize uploads, exports, filters, identifiers, and state transitions server-side.
- Consider CSRF, injection, CSV formula injection, object-level authorization, cross-tenant access, rate limits, and safe error handling.
- Do not weaken authentication, permissions, tenant isolation, audit logging, or production checks to make tests/demo flows pass.

## Environments and change control
- Local, staging, and production are separate. Prefer local tests and isolated staging validation.
- Production deployment, production database changes, destructive data operations, secret changes, and permission changes require explicit authorization and a documented safety/rollback plan.
- Never deploy merely because a change is committed or CI is green.
- Do not run demo seed/reset commands against real or production data.
- Keep existing release gates. A staging demo is not production approval.

## Commands and verification
Use the documented project workflow in README.md and docs/SETUP.md, docs/TESTING.md, docs/SECURITY.md, docs/ROLES_AND_ACCESS.md, and docs/OPERATIONS.md. Common local checks include:
- `python manage.py check`
- `python manage.py test`
- `python manage.py makemigrations --check --dry-run`

Inspect CI workflows and project docs before assuming additional linters, test runners, or deployment commands exist. Never claim a check passed unless it was executed and its result was observed.

## Definition of done
- Acceptance criteria are met and relevant tests are added or updated.
- Authorization, tenant isolation, privacy, and audit behavior are reviewed.
- Migrations are backward-aware and tested against the supported database where available.
- Documentation/configuration is updated where behavior or operations changed.
- Diff is reviewed; test results, limitations, risks, and rollback are recorded.
- No deployment, merge, or production action is implied by implementation completion.
