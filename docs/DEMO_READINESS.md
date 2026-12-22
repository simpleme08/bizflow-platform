# BizFlow local trial and HR demo readiness — December 2026

This document separates automated code readiness from the manual work-PC checks that must still be completed before the first trial.

## Current status

**Code preparation:** PRs #111, #113, #114, #117, #116, #118 and #119 have been merged to `main`. The three latest hardening PRs (#116 onboarding transaction/audit/date safeguards, #118 leave submission/audit atomicity, and #119 audit API role/method restrictions) each passed the Django CI suite, the separate Django test workflow, and the Windows local-trial workflow before merge. Earlier merged PRs added attendance geofence input validation, removed a duplicate ESS summary, and hardened BIR monthly remittance and minimum-wage-earner taxable-adjustment calculations. PR #85's 348-test PostgreSQL and 348-test Windows baseline remains historical evidence, not a current test count.

**Staging runtime:** not verified. The existing Render staging service is on a highly divergent legacy branch rather than current `main`; a safe branch cutover or a separate staging service is required before current fixes can be exercised there. No force-push or production change has been made.

**Work-PC runtime:** not yet verified. No claim is made that the application has been started or browser-tested on the work PC.

**Production:** locked. A successful local trial or CEO demo is not production approval.

## Local trial dataset

On a disposable local database, run `.\scripts\seed_local_trial_demo.ps1` after configuring `BIZFLOW_DEMO_PASSWORD` in the local `.env` file. The wrapper creates a pre-seed SQLite backup, forces local-only settings, and applies the configured local password to verified demo accounts for predictable sign-in.

The intended data includes:

- Eight named demo employees, a manager employee profile with three direct reports, and the demo ESS employee (10 employee profiles total).
- HR, SME, Manager, Employee and Super User role accounts.
- September 1–15, 2026: approved payroll period and approved payroll records.
- September 16–30, 2026: open payroll period and draft payroll records.
- Weekday attendance for the September 1–30 period, including late and overtime examples.
- Three pending leave requests and leave balances.
- `demo_employee` has an active current shift assignment and no current-day attendance record for live clock-in/out testing.
- Learning & Development includes a completed Workplace Safety certificate/competency record, a full session with Maria enrolled, and an open session for employee self-enrolment.
- The PowerShell wrapper resets only verified demo accounts to the configured `BIZFLOW_DEMO_PASSWORD`; unrelated accounts are untouched. The underlying management command preserves existing demo passwords when its reset flag is false.

The command must refuse production mode, remote database hosts, and a default organization containing non-demo employee records. The seed is transactional. Payroll records already approved or paid must not be financially rewritten or downgraded.

## What must pass before the work-PC trial

- [x] PR #85 PostgreSQL test suite and Windows SQLite setup/migrations/full-test suite passed (348 tests on each).
- [x] Local demo seed, configured-password authentication for the demo roles, local server startup, health/readiness/login/clock/training routes and custom CSS static-file smoke checks passed in Windows CI.
- [x] PRs #116, #118 and #119 passed Django CI, the separate Django test workflow, and Windows local-trial checks before merge.
- [ ] Confirm the post-merge `main` workflow run for the latest merged commit.
- [ ] In Render, retarget the existing `bizflow-hris-staging` service to the clean `staging/ceo-demo` branch created from current `main` (preserving the legacy branch `audit/leave-authorization-hardening-2026-11-24` unchanged). Confirm a current Supabase staging backup/restore point before triggering the deployment and migrations.
- [ ] Work-PC browser validation: visual layout, camera permission, photo capture, clock-in/out and proof storage.
- [ ] Login: HR, SME, Manager, Employee and Super User accounts authenticate.
- [ ] Employee directory and profile load without missing static assets.
- [ ] Attendance: employee clock login, camera permission, photo capture, clock-in, clock-out, and proof storage work in a real browser.
- [ ] Attendance: unauthorized roles and cross-organization records are denied.
- [ ] Leave: employee request, pending queue, approve/reject, and balance behavior work.
- [ ] Payroll: Sep 16–30 draft period preflight, processing, maker/checker approval, payslip access, and payment-state controls work.
- [ ] Payroll: Sep 1–15 approved history is visible and immutable.
- [ ] SME: can access people, attendance, scheduling and reports; cannot approve leave or manage/approve/pay payroll.
- [ ] Manager: can nominate only active direct reports for training; HR/SME can review nominations and waitlist when capacity is full.
- [ ] Employee: can self-enrol in published training and see only their own enrolments and competency achievements.
- [ ] Employee ESS: can access only their own profile, leave and permitted payroll/payslip records.
- [ ] Onboarding, Talent and HR Operations pages load and role restrictions are enforced.
- [ ] Training: tenant isolation, duplicate-enrolment protection, capacity waitlisting, session cancellation and completion/certificate metadata work.
- [ ] Reports and audit visibility are tenant-scoped.
- [ ] `/health/` and `/ready/` return expected local responses.

## Presenter walkthrough

1. Sign in as HR and review the organization dashboard.
2. Open Employees and inspect a complete employee profile, assignment and employment information.
3. Open Attendance and explain the relationship between shifts, actual attendance and payroll. Use `demo_employee` for the live clock-in/out and photo-proof test; the named employee records already contain seeded attendance for the demo date.
4. Open Leave and show pending requests, balances and the approval workflow.
5. Open Payroll and select September 16–30. Run confidence preflight, review exceptions and process the draft period. Use a separate authorized checker account for approval. Do not mark it paid unless the payment step is actually completed.
6. Open September 1–15 to show approved payroll history.
7. Open Reports and show attendance, leave and payroll outputs.
8. Sign in as the Employee role and verify self-service is limited to that employee.
9. Sign in as SME, review the seeded Workplace Safety course and completed record, then create a short course, schedule a session and record a completion; verify payroll and leave approval remain unavailable.
10. Sign in as Manager and nominate Carlo (a direct report) for the capacity-limited session; use HR/SME to approve the nomination and verify it is waitlisted.
11. Sign in as Employee (`demo_employee`), self-enrol in the open session, and verify own training history only.
12. Show Onboarding, Talent and HR Operations as additional HR platform capabilities.

## Demo boundaries

Do not claim these are production-ready without separate verification:

- Full Philippine payroll compliance for every holiday, rest-day, overtime and night-differential combination.
- Annual BIR reconciliation and complete 13th-month audit workflow.
- Bank disbursement or external payment execution.
- Production transactional email and password recovery.
- Customer self-service signup and live billing.
- Automated backup/restore, monitoring and incident response.
- Downloadable private certificate files, expiry reminders and revocation UI.
- Full production privacy, retention and legal review.

See `docs/master-checklist.md`, `docs/production-launch.md`, and `docs/FIRST_CUSTOMER_ACCEPTANCE_TEST.md`.

## Latest code hardening merged to main

- Attendance geofence coordinates are validated before distance calculations (PR #111).
- Duplicate ESS net-pay summary content was removed (PR #113).
- BIR monthly remittance aggregation checks completeness and allocates annual 13th-month exemption (PR #114).
- Payroll taxable adjustment recalculation preserves minimum-wage-earner exemptions and taxable supplementary compensation (PR #117).
- Onboarding creation, task generation and audit writes are atomic; date order is validated; workflow changes are blocked after tasks exist (PR #116).
- Leave submissions and their audit records commit or roll back together for both submission endpoints (PR #118).
- Detailed audit access is limited to explicitly allowed HR/executive roles, and the audit API is GET-only (PR #119).

## Staging cutover blocker

The current Render staging service (`bizflow-hris-staging`) is configured to deploy from the legacy branch `audit/leave-authorization-hardening-2026-11-24`, with substantial two-way divergence from `main`. I created `staging/ceo-demo` directly from current `main` as a clean, additive cutover target. The old branch remains untouched for rollback. The Render connector does not expose a service-branch update operation, so the branch setting must be changed in the Render Dashboard. Before deploying, confirm a current Supabase staging backup/restore point because the service start command applies migrations. Until the branch is switched and the new deploy is verified, login, clock-in/out, ESS visual layout, and other live staging behaviors remain unverified against the latest code.

## Production remains a separate gate

Real customer data requires PostgreSQL, HTTPS, managed secrets, exact host/CSRF configuration, shared cache, private object storage, transactional email, backups and a tested restore, monitoring/alerts, privacy/retention controls, customer acceptance testing, and qualified Philippine payroll/tax/employment/privacy review. Production deployment remains locked until every safety gate is signed off.
