# BizFlow HRIS master checklist

## Product and platform foundation

- [x] Django HRIS application foundation
- [x] Organization/tenant model and memberships
- [x] Role-based permissions and audit events
- [x] Employee master data and lifecycle
- [x] Effective-dated employee/assignment history
- [x] Workforce, scheduling and lifecycle integration
- [x] Attendance, time clock and atomic Excel import
- [x] Leave balances, requests and approvals
- [x] Payroll periods, salary/wage data and payroll processing
- [x] Adjustments, loans and final-pay workflow
- [x] PDF payslips
- [x] Philippine payroll/compliance foundations and reporting exports
- [x] Employee self-service and HR Hub
- [x] Onboarding
- [x] Recruiting, performance, benefits and offboarding foundations
- [x] HR Operations workflows
- [x] Reports and audit visibility

## SaaS and billing foundation

- [x] Free/Starter/Growth/Business plan catalog
- [x] Active-employee usage limits
- [x] Subscription state model
- [x] PayMongo checkout/subscriptions
- [x] Invoice synchronization
- [x] Plan changes and cancellation
- [x] Signed/idempotent PayMongo webhook handling
- [x] Billing audit events and tenant isolation

## Engineering and security foundation

- [x] Migration graph hardening
- [x] Regression test coverage across major workflows
- [x] Production secret fail-closed configuration
- [x] Secure production defaults
- [x] Health endpoint `/health/`
- [x] Database readiness endpoint `/ready/`
- [x] Render deployment configuration
- [x] Setup, architecture, API, security, testing and operations documentation

## Critical product hardening — required before claiming production-grade completeness

### Workforce and attendance

- [x] Replace continuous employee assignment as the only scheduling model with a true date-aware/recurring schedule model (workdays, rest days, rotating shifts and schedule exceptions).
- [x] Add an explicit approved Cover Shift workflow that can override an employee's normal shift for a specific work date without destroying the permanent assignment.
- [x] Store the covered shift/client/site context on the attendance event for payroll reconciliation.
- [x] Support multiple work segments in one date where operationally required; the current one-record-per-employee-per-date model is insufficient for split/double shifts.
- [x] Reconcile cover/unscheduled punches before payroll approval with a visible exception queue.
- [x] Add attendance policy configuration for grace periods, rounding, meal breaks and company-specific overtime rules.
- [x] Add optional site/device/geofence controls only where a customer requires them.
- [x] Move attendance proof photos to private persistent object storage before production; production configuration now fails closed unless private S3-compatible storage is configured; actual bucket provisioning remains an operational gate.
- [x] Establish photo retention, deletion and privacy controls.

### Payroll Confidence Engine

- [x] Add an effective-dated Philippine payroll rule registry with source provenance (baseline registry; production rule verification remains required).
- [x] Add migration-backed payroll calculation provenance hashes and snapshots.
- [x] Separate base pay, premium pay and statutory/tax classifications so taxable/non-taxable treatment is explicit instead of inferred from broad buckets.
- [x] Implement holiday + rest-day + overtime + night-differential stacking using the applicable effective rule set.
- [x] Implement explicit absence handling so an `ABSENT` attendance record reduces payroll rather than silently leaving full basic pay.
- [x] Add monthly statutory reconciliation so semimonthly rounding differences are reconciled rather than simply divided across periods.
- [x] Add regional wage-rate hard gates for minimum-wage earners and effective-date validation.
- [x] Add annual BIR reconciliation using only the appropriate approved/paid payroll records and explicit tax classifications.
- [x] Make 13th-month computation auditable against calendar-year basic salary actually earned.
- [x] Add a confidence preflight with `READY`, `REVIEW`, and `BLOCKED` outcomes and explainable exceptions.
- [x] Add regression scenarios for current SSS, PhilHealth, Pag-IBIG, BIR and DOLE/NWPC rules and maintain source/effective-date tests.
- [x] Add maker/checker payroll segregation so processing, approval and payment are not automatically the same authority.
- [x] Add payment-batch/disbursement workflow; bank files should be generated for upload to the customer's bank portal before any future automated bank integration.
- [x] Add payroll period-level reconciliation for gross, deductions, employer cost, net pay and payment totals.

### HR and employee lifecycle

- [x] Add configurable employee onboarding/offboarding checklists and required-document gates per organization.
- [x] Add employee document expiry notifications and configurable retention rules.
- [x] Add notifications/email delivery for approvals, payroll release, leave decisions and important HR events.
  - Transactional SMTP infrastructure, retryable notification outbox, leave decisions and payroll release/payment notifications are implemented.
- [x] Add self-service password recovery/email verification for production onboarding.

### Reporting and audit

- [x] Add exportable management reports with period filters and organization-specific reporting configuration.
- [x] Add audit-log search/filter/export and retention controls suitable for customer investigations.
- [x] Add operational exception dashboards for attendance, leave, payroll and billing.

### SaaS productization

- [x] Add organization self-service signup/invitation and controlled first-admin provisioning.
- [x] Add customer-facing billing/subscription management UI beyond backend endpoints.
- [x] Add provider failure/retry visibility for PayMongo and transactional email.
- [x] Add a documented customer migration/import path for employees, attendance and payroll opening balances.
- [x] Add client-configurable branding/site configuration rather than relying primarily on source-controlled client profiles.

## Final operational gate — required before real customer data

- [ ] Provision production PostgreSQL
- [ ] Configure production domain/DNS/HTTPS
- [ ] Configure production secrets and exact hosts/CSRF origins
- [ ] Configure PayMongo live account, plans, credentials and webhook
- [ ] Configure transactional email
- [ ] Enable automated backups and verify restore
- [ ] Configure monitoring and alerts
- [ ] Establish privacy/data-retention process
- [ ] Complete first-customer acceptance test
- [ ] Complete qualified Philippine payroll/tax/employment/privacy review

These final items depend on live infrastructure, third-party accounts and organizational controls. They cannot be truthfully marked complete from source control alone.

## Documentation index

- `README.md` — project entry point
- `docs/PRODUCT.md` — product scope and commercial model
- `docs/SETUP.md` — installation and environment setup
- `docs/ARCHITECTURE_AND_API.md` — architecture and routes
- `docs/API.md` — API reference
- `docs/ROLES_AND_ACCESS.md` — authorization model
- `docs/WORKFLOWS.md` — end-to-end workflows
- `docs/PAYROLL_AND_COMPLIANCE.md` — payroll/compliance boundary
- `docs/BILLING.md` — SaaS and PayMongo operations
- `docs/SECURITY.md` — security model
- `docs/TESTING.md` — test strategy
- `docs/OPERATIONS.md` — routine operations and releases
- `docs/production-launch.md` — production go-live gate
- `docs/CONTRIBUTING.md` — development workflow


## Recent staging hardening — 30 December 2026

- [x] PR #137 merged: recurring schedule and approved cover-shift resolution is used by clock-in, manual attendance and timekeeping import; attendance retains cover-shift provenance.
- [x] PR #138 merged: payroll role-boundary and cross-organization authorization regression tests.
- [ ] PR #139: private attendance-proof and employee-document tenant-isolation regression tests; Django CI and Windows local-trial checks passed, separate Django test workflow pending at the latest status update.
- [ ] Confirm fresh Supabase staging backup/restore point.
- [ ] Review the four Render demo startup flags safely; never expose their values.
- [ ] Review migration and rollback plan before staging deployment.
- [ ] Complete staging browser acceptance after a separately authorized, safety-gated deployment.

The latest verified staging-branch merge commit is `580f94a58748b6e3534508de4cf3c0a7f00de462`. The latest verified Render live commit remains `4ec7b9747f92be3055112d66269349219b725d6f`; merged staging changes are not assumed deployed. Production remains locked pending all operational, security, privacy and compliance gates.
