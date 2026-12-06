# BizFlow HRIS — Complete Feature Gap Audit
**Audit date:** 2026-12-06  
**Repository:** `simpleme08/bizflow-platform`  
**Baseline inspected:** `main`  
**Audit type:** Source-tree and implementation-surface review. No live database, staging service, or runtime was accessed.

## Executive assessment

BizFlow already has a substantial Django HRIS foundation. It is not a blank-slate product. The repository contains dedicated applications for employees, organization/tenancy, workforce, attendance, leave, payroll, ESS, reports, onboarding, talent, operations, notifications, accounts, and SaaS billing.

However, the existence of a model, route, or screen is not proof of a complete business workflow. This audit distinguishes implemented foundations from capabilities that are absent or require deeper workflow/security verification.

**Recommendation:** Do not add duplicate modules or perform a broad rewrite. Complete and stabilize existing workflows first, then add the missing Learning & Development module and deepen recruitment, benefits, performance and compliance workflows in small, independently testable releases.

## Repository evidence

Inspected:
- `README.md`
- `docs/PRODUCT.md`
- `docs/master-checklist.md`
- `docs/PAYROLL_AND_COMPLIANCE.md`
- `docs/ARCHITECTURE_AND_API.md`
- `docs/ROLES_AND_ACCESS.md`
- `docs/SECURITY.md`
- `docs/TESTING.md`
- Django app tree under `apps/`
- `config/settings.py`, `config/urls.py`
- Core model/view surfaces for employees, onboarding, talent, payroll and operations
- Open pull requests #57 and #58 metadata and descriptions

The master checklist currently marks many product foundations as complete. Those checkboxes should be interpreted as project claims, not independent proof that every edge case, screen, role, integration, and operational control is complete.

## Module-by-module assessment

| Domain | Source evidence | Assessment | Priority |
|---|---|---|---|
| Core HR / employee master | `apps/employees/models.py`, `views.py` | Employee profile, organization, department, position, employment type, manager, status, assignments, history and documents exist. Additional structured personal/statutory data, family/dependent records, contract versions, employee change approvals and richer HR file governance need validation or extension. | P1 |
| Organization / structure | `apps/organization/` | Tenants, memberships, departments, positions, employment types and cost centers exist. Multi-entity legal employer support, branch/location governance, job grades and advanced org chart are not established as complete. | P2 |
| Recruitment / ATS | `apps/talent/models.py`, `views.py` | Job openings, candidate records, applications and basic stages exist. Interview scheduling/evaluation, candidate attachments, screening history, requisition approvals, offer letters/approvals, communication history and conversion controls are not established by the inspected models/API. | P1 |
| Onboarding | `apps/onboarding/` | Organization workflows, task templates, employee onboarding records, required documents and tasks exist. Verify employee/manager self-service, account provisioning, equipment issue/return and probation/regularization gates end-to-end. | P1 |
| Attendance / timekeeping | `apps/attendance/` | Clocking, attendance, import, private proof views and tests exist. Recent work includes scheduling/cover-shift/segments. Verify device integration, exceptions, corrections, offline behavior, geofence consent and staging storage end-to-end. | P0 |
| Scheduling / workforce | `apps/workforce/`, `apps/scheduling/` | Shift templates, clients/sites, assignments and scheduling APIs exist. Verify full calendar UX, shift swaps, rest-day rules, coverage and manager/SME scope. | P0 |
| Leave | `apps/leave/` | Leave types, balances, applications and decisions exist. Tenant/authorization/transactional hardening is under review in open PRs #57/#58; verify balance accrual, carryover, cancellation, encashment and statutory leave policy coverage. | P0 |
| Payroll | `apps/payroll/` | Salary, salary history, payroll profiles, statutory identifiers, wage rates, rule sets, periods, records, adjustments, loans, final pay, payslips, preflight, disbursement and remittance exports exist. A rule registry and exports are not proof of current legal correctness or direct agency filing. Validate all rules against current official sources, configuration provenance, payment ledger/idempotency and approval segregation. | P0 |
| Performance | `PerformanceCycle`, `EmployeeGoal`, `PerformanceReview` in `apps/talent/models.py` | Cycles, goals and reviews exist. Self-assessment, configurable forms, competency library, 360 feedback, calibration, PIP and development plans are not established as complete. | P2 |
| Benefits | `BenefitPlan`, `BenefitEnrollment` | Plan and enrollment foundations exist. Dependent eligibility, life events, claims/reimbursements, evidence, contribution deductions and provider reconciliation are not established. | P2 |
| Offboarding | `OffboardingRecord` and talent APIs | Separation record, required document/clearance fields and status workflow exist. Verify automated account/membership revocation, asset return, clearance sign-off, final-pay integration, exit interview and audit evidence. | P0 |
| Learning & Development / LMS | No dedicated training/LMS app or training course/session/enrollment models found in inspected app tree. | **Major functional gap.** Add course catalog, training sessions, enrollment, attendance, assessments, completion, certificates, expiry reminders, skills/competency links and training analytics. Prefer external LMS integration for full video/course delivery rather than building a video platform in v1. | P1 |
| HR operations / employee relations | `apps/operations/` | Policies, acknowledgements, announcements, approvals, profile changes, projects/timesheets and connector metadata exist. Confidential grievance/incident/disciplinary case management with restricted case-level access is not established. | P2 |
| ESS / MSS | `apps/ess/`, `apps/operations/` | Employee self-service and employee hub APIs exist. Validate full manager team dashboard, delegated approvals, personal-data change flow, document access and accessibility. | P1 |
| Reports / analytics | `apps/reports/`, `apps/core/audit_views.py` | Reports and audit visibility exist. Validate custom report builder, scheduled delivery, saved filters, exports, data dictionary and report-level permission controls. | P2 |
| Documents / compliance | `EmployeeDocument`, operations document models, private file views | Document records and private file access exist. Validate malware scanning, file type/content verification, retention/legal hold, versioning, access logging and lifecycle-wide document requirements. | P0 |
| Integrations / automation | `ExternalConnector` stores connector metadata; notifications and PayMongo integration exist | Connector metadata is not a live integration. Email delivery is provider-dependent; no verified biometric, accounting, banking API, e-signature or government e-filing integration was established. Keep bank/government submission as controlled exports until official APIs and contracts are verified. | P2 |
| Security / privacy / reliability | tenant and permission patterns, audit events, production checks and tests exist | Open PRs #57/#58 contain important unmerged tenant and transactional approval hardening. Verify branch/CI state and review before merge. Confirm MFA, rate limits, audit coverage, backup restore, monitoring, incident response, privacy requests and data retention operationally. | P0 |
| SaaS administration | `apps/organization/` billing, PayMongo modules | Subscription/plan foundation exists. Validate tenant onboarding, admin invitation, plan entitlements, support/admin access controls and provider failure recovery. | P2 |

Priority:
- **P0:** release/security/data-integrity gate; resolve before production.
- **P1:** essential HRIS capability for a complete SMB product.
- **P2:** advanced/enterprise capability or customer-dependent integration.

## Important existing pull requests

- **#57 — tenant-scoped HR workflow hardening:** described changes include selected-tenant payroll summaries, active membership checks, self-approval prevention, time-clock method guard and regression tests. It is draft and unmerged.
- **#58 — transactional HR approvals:** described changes include approver eligibility, row locking, transactional state changes and audit rollback tests. It is draft and unmerged; it is based on the #57 audit branch.

These should be reviewed and validated as a dependency chain. Do not bypass them by independently reimplementing the same approval/security logic.

## Immediate implementation roadmap

### Release 0 — Stabilize current core (P0)
1. Review #57 and #58 diffs, CI runs, migration drift and merge base; resolve and merge only after checks pass.
2. Re-run tenant isolation tests for every employee, attendance, leave, payroll, document, onboarding, talent and operations endpoint.
3. Verify attendance photo upload and private retrieval on staging using the configured private object storage; do not weaken proof requirements to hide storage failures.
4. Verify payroll calculation provenance, current official effective dates, wage region/category, MWE handling, statutory reconciliation, maker/checker and payment idempotency.
5. Verify offboarding access revocation and preserve historical records.
6. Verify backups and restore, email delivery, alerts and data retention before production.

### Release 1 — Complete employee lifecycle and ATS (P1)
1. Add recruitment requisition approval, candidate file attachments, interview schedule/evaluation, stage history, offer approval and hire conversion.
2. Add contract/employee document versioning and employee/manager onboarding tasks.
3. Add probation/regularization review and controlled employment changes.
4. Complete ESS/MSS manager approvals and team views.

### Release 2 — Learning & Development (P1; new module)
Build a tenant-scoped `training` app:
- Course catalog and categories
- Course owner/instructor
- Session schedule, capacity and enrollment
- Employee/manager nomination and approval
- Attendance and completion tracking
- Assessment results and feedback
- Certificate records, issue/expiry dates and reminders
- Employee skills/competency links
- Training needs and training history
- Reports by employee, department and course
- Optional Moodle/external LMS connector for content hosting

Acceptance criteria:
- Every query and mutation is scoped to the active organization.
- Employees can view assigned courses and their own history only.
- Managers can nominate direct reports only within their authorized scope.
- HR/training admins can manage courses and sessions for their organization.
- Enrollment and completion transitions are validated and audited.
- Duplicate enrollment and over-capacity enrollment are rejected transactionally.
- Certificate files use private storage and authorized download.
- Tests cover unauthenticated, wrong-role, inactive-membership, cross-tenant, duplicate, capacity and invalid-state cases.

### Release 3 — Advanced talent and employee relations (P2)
- Competency library, skill matrix and career paths
- Self/manager/peer/360 review workflows and calibration
- Performance improvement plans
- Benefits life-event/dependent/claim workflows
- Confidential employee relations cases with strict access and audit
- Succession planning and workforce analytics

### Release 4 — Integrations and enterprise administration (P2)
- Verified biometric device connectors
- Accounting/payroll journal exports and reconciliation
- Bank upload formats and payment reconciliation
- E-signature and document workflow
- External LMS connector
- Custom reports and scheduled delivery
- Multi-entity legal employer and advanced organization chart

## Non-negotiable implementation rules

- Keep production deployment locked until staging acceptance and all production safety gates pass.
- Build new modules on a dedicated feature branch and submit a pull request; do not commit directly to `main` or production branches.
- Do not run data migrations against staging/production without a reviewed migration plan, backup and explicit release authorization.
- Do not treat connector metadata as a functioning integration.
- Do not claim legal compliance or government e-filing without current authoritative validation and actual integration evidence.
- Do not expose government IDs, bank details, employee files or payroll data in logs or broad report payloads.
- Every new feature must include authorization, tenant isolation, audit coverage, tests, documentation and rollback notes.

## Verification still required

This was a source review through GitHub. It did not execute Django tests, migrations, browser flows, staging requests, storage probes, email delivery, payroll calculations against official tables, or backup restoration. Those remain unverified until run in the corresponding environment.
