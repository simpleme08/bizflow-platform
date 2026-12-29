# BizFlow local trial and HR demo readiness — 30 December 2026

This document separates automated code readiness from the manual work-PC checks that must still be completed before the first trial.

## Current status — 30 December 2026

**Code and CI:** PRs #132 (Pantone Aqua Splash UI), #133 (attendance GPS/geofence and provisional 90-day retention controls), #137 (recurring and approved cover-shift clocking), #138 (payroll authorization/tenant-isolation regression tests), and #139 (private-media tenant-isolation regression tests) are merged into `staging/ceo-demo`. The latest staging-branch merge commit is `6eade7f0d3cdd3eadddc83aa8c2745346c124a15`. GitHub Actions `Django CI` and `Django tests` passed for the preceding staging commit `580f94a58748b6e3534508de4cf3c0a7f00de462` (runs 876 and 2114). All required PR #139 checks passed, including `Django CI`, the Windows local-trial job, and the separate `Django tests` workflow (run 2115). These are automated repository checks, not live browser acceptance.

**Render configuration:** `bizflow-hris-staging` is configured to use `staging/ceo-demo`; auto-deploy is disabled. The latest verified live deployment remains commit `4ec7b9747f92be3055112d66269349219b725d6f` from 29 December 2026. The newer staging commits are not yet live. The service start command runs `python manage.py migrate --noinput` before Gunicorn starts.

**Deployment gate:** A fresh Supabase staging database backup/restore point has not been confirmed. The four demo startup flags have not been reviewed. Do not trigger deployment or migrations until the backup and startup-flag review are complete. No staging deployment, migration, data reset, or retention deletion has been run as part of this status check.

**Live runtime and work-PC:** not verified. The readiness and health URLs could not be independently retrieved by the available browser checker, and the 28 December Render log query returned no entries. No conclusion about current application health or browser behavior should be drawn from those facts.

**Production:** locked. A successful staging deployment or CEO demo is not production approval.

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
- [x] Confirm Render service configuration points to `staging/ceo-demo` and preserves the legacy branch.
- [ ] Confirm a fresh Supabase staging backup/restore point before deployment.
- [ ] Deploy the current staging commit and verify migrations, startup, `/health/` and `/ready/`.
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

## Latest code hardening in the staging branch

- Attendance geofence coordinates are validated before distance calculations (PR #111).
- Duplicate ESS net-pay summary content was removed (PR #113).
- BIR monthly remittance aggregation checks completeness and allocates annual 13th-month exemption (PR #114).
- Payroll taxable adjustment recalculation preserves minimum-wage-earner exemptions and taxable supplementary compensation (PR #117).
- Onboarding creation, task generation and audit writes are atomic; date order is validated; workflow changes are blocked after tasks exist (PR #116).
- Leave submissions and their audit records commit or roll back together for both submission endpoints (PR #118).
- Detailed audit access is limited to explicitly allowed HR/executive roles, and the audit API is GET-only (PR #119).
- Pantone Aqua Splash styling is applied to shared application CSS, login and ESS while preserving the existing ESS information architecture (PR #132).
- Clock In GPS metadata, geofence checks, role-scoped location visibility and the camera canvas mirror correction are included. The 90-day GPS retention default remains provisional; the cleanup command is dry-run unless explicitly executed (PR #133).
- Clock-in, manual attendance and timekeeping import resolve recurring schedules and approved cover shifts consistently, retaining cover-shift provenance (PR #137).
- Payroll role-boundary and cross-organization authorization regression tests cover prohibited processing, approval and payment actions (PR #138).
- Private attendance-proof and employee-document tenant-isolation regression tests are merged in PR #139; its Django CI, Windows local-trial and Django tests workflows passed.

## Staging release blocker

The Render service is already configured for the isolated `staging/ceo-demo` branch; the legacy branch remains untouched. The staging branch intentionally contains staging-specific changes and is not to be force-pushed or replaced as part of this release. Before deployment, confirm a fresh Supabase staging backup/restore point and safely review the four demo startup flags without exposing their values. Then review the migration plan and rollback path. Only after those checks should staging be deployed and browser acceptance performed. The merged UI, GPS/geofence, scheduling, payroll authorization and private-media security changes are CI-verified but are not live on Render.

## Production remains a separate gate

Real customer data requires PostgreSQL, HTTPS, managed secrets, exact host/CSRF configuration, shared cache, private object storage, transactional email, backups and a tested restore, monitoring/alerts, privacy/retention controls, customer acceptance testing, and qualified Philippine payroll/tax/employment/privacy review. Production deployment remains locked until every safety gate is signed off.
