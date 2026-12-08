# Employee Relations and Saved Reports — Integration Notes (2026-12-09)

## Scope

This change selectively ports Employee Relations and the saved report builder onto the staging integration branch. It does not merge the divergent feature branch wholesale and does not authorize deployment.

## Employee Relations

### Roles and trust boundaries
- Employee accounts with `report_employee_relations` may submit a confidential intake and view only their own intake status.
- HR, CEO, owner, and super-user roles have the `manage_employee_relations` permission. The HR workspace is separately gated by this permission.
- A case is visible only to its opener, owner, or explicitly granted participant, and only while the account retains the HR permission.
- Investigator grants may add case notes. Observer grants are read-only.
- Case status transitions are limited to OPEN → UNDER_REVIEW/RESOLVED → CLOSED.
- Confidential case models are intentionally not registered in the generic Django admin because that interface does not enforce organization membership and per-case grants.

### API routes
- `GET/POST /api/employee-relations/`
- `GET /employee-relations/` — restricted HR workspace
- `GET /employee-relations/report/` — employee confidential intake page

### Audit and privacy
- Audit events record case identifiers, categories, status, actor, and grant metadata; they do not copy intake summaries or case-note bodies.
- Case and intake text is bounded to 10,000 characters.
- Every query is scoped to the active organization. Employee-facing responses do not include intake summaries or case notes.

## Saved report builder

### Datasets and permissions
- Attendance and leave datasets require `view_reports`.
- Payroll datasets additionally require `view_payroll`, including when a saved report is shared.
- Private definitions are visible only to their creator. Shared definitions are visible only inside their organization and only to users with the relevant dataset permission.

### API routes
- `GET/POST /api/reports/saved/`
- `POST /api/reports/export/`

### Export controls
- Dataset columns and filter keys are allowlisted; arbitrary ORM field paths are not accepted.
- Queries are tenant-scoped; payroll exports also scope the payroll period to the same organization.
- CSV formula-like values are prefixed to reduce spreadsheet formula injection risk.
- Exports are limited to 20,000 rows and returned with private/no-store and nosniff headers.
- Export runs are recorded with row count and filter snapshot; audit details do not contain row contents.

## Verification and release gates

Required CI checks:
1. Django migration consistency (`makemigrations --check --dry-run`).
2. PostgreSQL migrations.
3. Full automated test suite.
4. Production deployment checks.
5. Cache connectivity check.

Required browser/UAT checks after explicit staging release approval:
- Employee submits an intake; another employee cannot view its summary or status.
- HR sees intake queue, converts an intake, and can access only assigned cases.
- Unassigned HR cannot view case details or add notes.
- Investigator can add notes; observer cannot.
- A user who loses HR permission loses access to the case.
- Report-authorized user can save and export tenant-scoped attendance/leave reports.
- Shared payroll report is hidden and cannot be exported without `view_payroll`.
- Formula-like CSV values are treated as text in spreadsheet clients.

## Rollback

Do not reverse migrations after they have been applied to a shared environment without an explicit data-preserving rollback plan. Before staging release, take a staging database backup. If a code rollback is needed after migration, retain the additive tables and roll back application code first; assess data retention before dropping tables.

## Current status

Draft PR only. No staging deployment, production migration, production data change, or secret change is performed by this integration work.
