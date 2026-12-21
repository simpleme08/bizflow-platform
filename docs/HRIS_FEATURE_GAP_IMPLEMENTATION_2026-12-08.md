# BizFlow HRIS Feature Gap Implementation — 8 December 2026

## Release scope

This release consolidates the missing-feature implementation into one reviewable change set. The features are not production-approved until the consolidated CI matrix and staging acceptance checks pass.

| Area | Implemented in this release | Explicitly not claimed |
|---|---|---|
| Learning & Development | Course and competency catalog, sessions, employee enrollment, manager nominations, capacity/waitlist, cancellation/promotion, completion, competency award and certificate issuance metadata | Assessment question banks, certificate PDF/storage, reminder scheduler, external LMS |
| Recruitment & talent lifecycle | Requisition approval, application stage history, interviews and assigned interviewer evaluation, offer approval/acceptance, hire conversion, probation reviews | Candidate portal, resume attachment handling, e-signature, multi-stage budget approval |
| Benefits | Employee dependents, active-enrollment claims, independent HR decisions, payment reconciliation reference, employee self-service | Provider integrations, document evidence upload, actual reimbursement/payment execution |
| Performance | Self-assessment, manager feedback limited to direct reports, HR feedback, improvement plans and progress check-ins | Calibration, 360 survey automation, competency matrix and succession planning |
| Employee relations | Confidential employee intake, HR triage, restricted case participants, private notes and controlled case status | Evidence attachments, legal hold, configurable retention, external reporting hotline |
| Reports | Saved tenant-scoped attendance/leave/payroll definitions, allowlisted columns, permission-gated CSV export, export history, CSV formula mitigation and 50,000-row cap | Scheduled delivery, advanced pivots/aggregations, user-defined SQL |

## Security boundaries

- Every new record lookup is constrained to the active organization.
- Employee self-service endpoints return only the authenticated employee's records.
- Manager nomination and performance feedback are limited to direct reports.
- Requisition, offer and benefit-claim decisions enforce independent reviewer checks.
- Confidential employee-relations reports are not linked to the employee's case access after HR conversion. Case notes are visible only to the case opener, owner and explicitly granted participants.
- Payroll report datasets and summary metrics require payroll permissions.
- Mutations and audit records are written transactionally where implemented. Audit metadata excludes confidential case summaries and note bodies.
- CSV exports sanitize formula-leading values and are capped to limit resource use.

## Production and compliance gates — still open

1. Philippine payroll calculations need source-validated, effective-dated SSS, PhilHealth, Pag-IBIG, BIR, minimum-wage, overtime, holiday, night-differential and 13th-month rules, plus qualified review. No statutory rates are guessed or introduced by this feature release.
2. Render staging environment, worker/scheduler configuration and application startup still need live verification.
3. Supabase private object-storage upload, retrieval, access denial and recovery need live verification.
4. SMTP delivery, bounce/error handling and notification scheduling need live verification.
5. Database backup restoration and incident recovery need a recorded drill.
6. Payroll preflight, approval/payment segregation and production fail-closed behavior need end-to-end staging acceptance.
7. Browser-based acceptance must cover HR, manager, SME, employee and assigned interviewer roles, including tenant boundary and unauthorized-access cases.

**Deployment status:** no staging or production deployment or migration was performed as part of this feature implementation. Production remains locked pending all safety gates above.
