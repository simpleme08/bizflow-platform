# BizFlow HRIS intensive sprint audit — 2026-12-01

## Scope and safety boundary

This audit reviewed the Django monolith at `83f7e97541a5124fb0dc4d744b8ca41e2ba2da50` across tenant isolation, authorization, employee lifecycle, attendance, leave, payroll, documents, reports, billing, frontend navigation, deployment configuration, and tests.

No production systems, production data, deployments, pull-request merges, or secret values were accessed or changed. All implementation work is isolated to `codex/audit-sprint`.

## Architecture snapshot

- Django 5.2 application with server-rendered templates and JSON endpoints.
- Shared-database, row-scoped multi-tenancy through `Organization` and `OrganizationMembership`; the intended request boundary is `current_membership()` with an explicit session or `X-Organization-ID` tenant selection for multi-organization users.
- Domain modules cover accounts, organization/billing, employee records, workforce scheduling, attendance, leave, payroll, onboarding, talent, operations, ESS, reports, and audit/notifications.
- PostgreSQL, Redis, S3-compatible private storage, and PayMongo are mandatory production integrations. Development defaults to SQLite and local-memory cache.
- A Render Blueprint declares a web service and a maintenance cron service. GitHub Actions validates migrations, migrations against PostgreSQL, tests, and production deployment checks.

## Verified findings fixed in this branch

### H-01 — Payroll summary ignored the active tenant

`/api/payroll/summary/` selected the first active membership rather than the selected membership. A multi-organization user could therefore receive a payroll summary from an unintended tenant. The endpoint now uses `current_membership()` and fails closed without a valid active tenant.

### H-02 — Deactivated memberships retained sensitive self-service access

The employee profile and production payslip endpoints relied on the authenticated user-to-employee relation without requiring an active organization membership. Existing sessions could retain access after membership deactivation. Both endpoints now require an active membership for the employee's organization before returning sensitive HR or payroll data.

### H-03 — Self-approval paths in workflow controls

Leave approval, generic HR Operations approvals, and profile-change decisions allowed a requester/employee with a privileged membership to approve their own request. Leave now enforces the prohibition in both its service model and HTTP endpoint. Generic approvals and profile changes reject self-decision attempts.

### H-04 — Time-clock method guard attached to the wrong function

The HTTP-method decorator applied to an internal clock-control helper instead of `clock_action`. Unsupported methods could cause an error path instead of an explicit method rejection. The guard now protects the endpoint itself.

### UX-01 — Active tenant was not visible in the main application header

The shared navigation now displays the active organization and links to the existing organization-selection workflow. This makes the currently scoped tenant visible while preserving all existing navigation, permissions, and routes.

## Regression coverage added

- Multi-tenant payroll summary refuses a period from the non-selected tenant.
- Employee profile access is denied after membership deactivation.
- Employee self-approval of leave is denied.
- Requesters cannot decide their own generic approvals.
- Employees cannot decide their own profile-change requests.
- Payslip download is denied after membership deactivation.
- Unsupported time-clock methods return `405` without creating attendance.

## Findings requiring follow-up

### P0 / release-blocking

1. Obtain a qualified, current Philippine payroll, tax, labor, and privacy review before customer payroll processing. The repository contains confidence controls but should not claim legal or tax compliance without that review.
2. Exercise backup, restoration, incident response, S3 retention, and access reviews in the real production environment. This audit intentionally did not access production.
3. Run the complete PostgreSQL/Redis-backed suite and production configuration checks in CI before merging any change.

### P1 / high priority

1. Tenant protection is convention-based. Most endpoints use `current_membership()`, but the payroll-summary defect demonstrates that a local query can bypass the convention. Introduce a reusable tenant-scoped service/query boundary and add multi-tenant negative tests for every sensitive endpoint family.
2. Render starts the web process with `migrate` and optional account provisioning. Move schema migration and account bootstrap to a controlled release/runbook step to avoid startup races and unexpected privileged changes during process replacement.
3. The `ExternalConnector.configuration` field warns that it contains no secrets but does not enforce that rule. Store connector secrets in a dedicated secret manager or encrypted credential store, reject secret-like keys at the API boundary, and audit access.
4. Document, approval, onboarding, talent, and operations workflows are useful foundations but lack a common state-transition policy, assignment/escalation rules, and consistent segregation-of-duties model.

### P2 / product and maintainability

1. The service layer has duplicated authorization and membership checks. Consolidate common authentication, tenant, and permission handling into documented decorators/services.
2. Leave types are globally scoped while balances are per employee. Decide whether leave policies must be organization-scoped before multi-customer rollout.
3. Several UI modules fetch permissions client-side to hide navigation. The server-side checks are present and must remain authoritative; use progressive enhancement and an explicit active-tenant indicator consistently across pages.
4. Add end-to-end browser coverage for multi-tenant switching, payroll maker/checker/payment separation, offboarding, schedule exceptions, and document access.

## Test evidence and current blocker

Local test execution was attempted with `python manage.py check` and `python manage.py test`, but this workspace has only the inaccessible Windows Store Python alias. `py -3.13` also reports that no Python installation is present. No dependency installation or runtime change was performed locally.

The branch includes regression tests for every implemented fix. The required next evidence is a GitHub Actions run (Python 3.12 with PostgreSQL and Redis) after the draft pull request is created.
