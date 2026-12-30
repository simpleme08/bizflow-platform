# BizFlow local trial and HR demo readiness — 30 December 2026

This document separates automated code readiness from the manual work-PC checks that must still be completed before the first trial.

## Current status — 30 December 2026

**Staging code:** PRs #132, #133, #137–139, #141–148 and #150, #152 and #153 are merged into `staging/ceo-demo`. PR #147 adds the isolated High Speed Internet Support Manila demo dataset command; PR #148 corrects staging-only environment guards and adds an explicitly disabled HSIS seed-on-start switch; PR #150 enforces first-login password change for newly created HSIS demo accounts and safely reuses the existing staging demo password when the HSIS-specific setting is absent.

**Staging branch head:** PR #153 (duplicate leave-type index removal) merged as `99d5ece1cded540c6b9c0f4c481dd0e6d22f6ed8`, followed by PR #152 (this readiness documentation refresh) merged as `60f3e53782a7146ca1c83879b9011fda365f8ece`. PR #153's Django CI, PostgreSQL migration/tests and Windows local-trial checks passed. PR #152's Django CI and Windows local-trial checks passed. The migration is merged in source control but has not been applied to the live staging database.

**Render configuration:** The `bizflow-hris-staging` service is configured for `staging/ceo-demo`; auto-deploy remains disabled. The latest deployed Render commit remains `4ec7b9747f92be3055112d66269349219b725d6f`; newer staging code is not live. `DJANGO_ENV=staging`, `DJANGO_DEBUG=False`, and `DJANGO_STORAGE=s3` are configured without triggering a deploy. All staging demo startup mutation flags are explicitly false, including `BIZFLOW_HSIS_DEMO_SEED_ON_START=false`.

**Demo data:** PR #147's HSIS Manila seed command is merged, but it has not been run against the staging database. It creates an isolated organization with 13 employee profiles, an owner account, three clients/sites, three shifts, recurring schedules, leave scenarios and synthetic completed-workday attendance. The command supports transaction-rollback dry run and refuses production. No seed, account reset, staging migration or retention deletion has been executed.

**Database security hardening:** Supabase `anon` and `authenticated` no longer have `USAGE` on `public` or direct table/sequence/function grants. PostgreSQL-owned future tables no longer receive default grants to those roles. The post-change security scan reports no RLS-exposure findings; RLS is not enabled on the Django tables themselves, so do not re-enable Supabase REST exposure without an explicit policy rollout.

**Backup and operational blockers:** A fresh Supabase staging backup/restore point is not confirmed; the connected Supabase project is active, but the available integration does not expose a verified backup/restore-point record. A database privilege audit found 78 public tables initially granted to both `anon` and `authenticated`; direct schema/table/sequence/function access for those API roles and the `postgres` role's default grants to them were revoked, then re-queried to confirm no remaining direct table grants and no `public` schema USAGE. The Supabase security issue scan no longer reports the RLS-disabled tables as API-exposed. RLS itself remains disabled on the 78 Django-owned tables, so keep Supabase REST access disabled for those roles and treat a future RLS policy rollout as a separately tested hardening task. Private S3 storage credentials are configured, but bucket connectivity and private upload/download have not been independently verified. Render SMTP host configuration is absent, so outbound transactional email and password recovery are not verified; code-level notification/outbox infrastructure does not prove delivery.

**Runtime and browser acceptance:** not verified. CI Windows local-trial smoke tests are not a substitute for live Render browser acceptance. No claim is made that the deployed app currently passes clock-in/out, camera, geofence, role, payroll or private-storage workflows.

**Production:** locked. A staging deployment or CEO demonstration is not production approval.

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

## What must pass before the staging CEO demo

- [x] Aqua Splash shared styling, login and ESS changes merged (PR #132).
- [x] Clock-in GPS capture, accuracy metadata, geofence validation, role-scoped location visibility and provisional 90-day retention controls merged (PR #133).
- [x] Recurring schedule and approved cover-shift resolution regression coverage merged (PR #137 and #146).
- [x] Payroll authorization and tenant-isolation regression coverage merged (PR #138).
- [x] Private attendance-proof and employee-document tenant-isolation regression coverage merged (PR #139).
- [x] Statutory payroll remittance export audit logging merged (PR #142).
- [x] Staging demo password reset hardening and unique temporary credentials merged (PR #143); existing accounts are not automatically rotated.
- [x] CSV formula-injection hardening merged (PR #144).
- [x] Employee document retention hold and conservative retention cutoff merged (PR #145); cleanup command has not been run.
- [x] Isolated HSIS Manila demo seed command merged (PR #147); staging data has not been seeded.
- [x] Exact staging environment guard and disabled-by-default seed-on-start control merged (PR #148).
- [x] PR #150 first-login password-change safeguard and existing staging password fallback merged after Django CI, Windows local trial, PostgreSQL migration/tests and production deployment checks passed.
- [x] PR #153 removes the duplicate LeaveType code unique index in a migration while preserving field-level uniqueness; Django CI, PostgreSQL migration/tests and Windows local-trial checks passed. The migration is not yet applied to staging.
- [x] PR #152 refreshes this readiness documentation; Django CI and Windows local-trial checks passed.
- [ ] Verify the latest staging branch head workflows and deployment readiness before applying migrations.
- [ ] Confirm a fresh Supabase staging backup/restore point before deployment or seeding.
- [x] Revoke public Supabase REST role access to the 78 Django-owned public tables and remove PostgreSQL default grants to `anon`/`authenticated`; post-change checks confirmed no direct grants and no public-schema USAGE. Keep RLS policy rollout as a separate, tested task.
- [ ] Review migrations and rollback plan; verify all startup mutation flags remain false before deployment.
- [ ] Verify private S3 storage connectivity and private upload/download.
- [ ] Configure and verify staging SMTP delivery or document email-dependent demo steps as unavailable.
- [ ] Authorize a staging deployment; auto-deploy is disabled and no deployment is authorized by this checklist.
- [ ] Verify migrations, startup, `/health/` and `/ready/` after deployment.
- [ ] Browser UAT: login, employee directory/profile, leave request/approval, payroll roles and reports.
- [ ] Browser UAT: camera permission, clock-in GPS/accuracy capture, geofence acceptance/rejection, clock-out validation, and return to the clock login/landing page after each transaction.
- [ ] Verify HR/executive-only GPS visibility and cross-organization denial.
- [ ] Verify employee, HR, SME, manager and owner/super-user access boundaries.
- [ ] Confirm the HSIS organization, 13 employee profiles, clients/sites, shifts, recurring schedules, leave examples and synthetic historical attendance only after an approved backup and controlled seed run.
- [ ] Confirm the 90-day GPS retention period remains provisional pending CEO discussion; do not run purge commands during demo preparation.
- [ ] Confirm document-retention holds are respected; do not execute retention deletion as part of demo setup.
- [ ] Confirm onboarding, talent, HR operations and training pages load and role restrictions are enforced.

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

- Pantone Aqua Splash styling is applied to shared application CSS, login and ESS (PR #132).
- Clock In captures GPS coordinates and accuracy; geofence checks apply to clock-in and clock-out; clock-out does not store a second location point. Location visibility is role-scoped. The 90-day GPS retention default is provisional; cleanup is dry-run unless explicitly executed (PR #133).
- Clock-in, manual attendance and timekeeping import resolve recurring schedules and approved cover shifts consistently, retaining cover-shift provenance (PR #137 and #146).
- Payroll role-boundary and cross-organization authorization regression tests cover prohibited processing, approval and payment actions (PR #138).
- Private attendance-proof and employee-document tenant-isolation regression tests are merged (PR #139).
- Statutory payroll remittance export actions are audit-logged without employee identifiers or CSV contents (PR #142).
- Staging demo password repair uses unique temporary credentials and one-time no-store responses; existing accounts are not automatically rotated (PR #143).
- Audit CSV exports neutralize spreadsheet formula-injection prefixes and use private/no-cache response headers (PR #144).
- Employee document retention supports legal holds; the existing `updated_at` cutoff is a conservative proxy, and the cleanup command has not been run (PR #145).
- Recurring schedule regression coverage includes approved cover shifts, rest days, HR manual attendance and timekeeping imports (PR #146).
- HSIS Manila seed creates an isolated tenant and synthetic demo dataset; production guard, conflict checks and dry-run rollback are included (PR #147).
- Staging startup guards require the staging environment and exact HTTPS Render staging hostname. The HSIS seed-on-start flag is disabled by default and currently false in Render (PR #148).
- PR #150 adds first-login password-change enforcement for newly created HSIS demo accounts and reuses the existing staging demo password only when the HSIS-specific value is absent; required PR CI passed and the change is merged.
- PR #153 removes the duplicate `LeaveType.code` unique constraint/index while retaining the field-level unique constraint; its migration is merged but not yet applied to staging.

## Staging release blocker

The Render service remains on its existing live deployment and auto-deploy is disabled. Its start command runs `python manage.py migrate --noinput` before Gunicorn, so a manual deploy also applies pending migrations. The merged staging branch is not live. Before deployment, confirm a fresh Supabase staging backup/restore point, inspect startup flags without exposing secret values, review migrations and rollback, and verify private storage connectivity. Keep all startup mutation flags false until deployment is authorized and the data-seed decision is made. Only after backup confirmation and explicit staging deployment authorization should the HSIS seed be run, preferably first with `--dry-run`, followed by a controlled real seed. No staging data has been seeded by this work.

After deployment, perform browser acceptance for the clock transaction reset, camera, GPS/geofence, role boundaries, private media, leave, payroll, reports and HR workflows. CI green is not live acceptance.

The stored clock-in GPS coordinates and accuracy have a provisional 90-day retention period, pending CEO discussion and revision. Do not treat this as permanent policy or run a purge during demo preparation.

## Production remains a separate gate

Real customer data requires PostgreSQL, HTTPS, managed secrets, exact host/CSRF configuration, shared cache, private object storage, transactional email, backups and a tested restore, monitoring/alerts, privacy/retention controls, customer acceptance testing, and qualified Philippine payroll/tax/employment/privacy review. Production deployment remains locked until every safety gate is signed off.
