# BizFlow staging integration and Employee 201 plan

**Date:** 2026-12-08  
**Status:** Draft integration; Employee 201 foundation implemented, with UI editing and full verification still outstanding.  
**Target:** `audit/leave-authorization-hardening-2026-11-24` (staging integration only).  
**Explicit exclusions:** No merge to `main`; no production deployment; no production data or secret changes.

## 1. Integration baseline and constraints

The staging Render service is configured to track `audit/leave-authorization-hardening-2026-11-24`, with automatic deploys disabled. This integration branch is created from that staging branch so that its baseline matches the currently configured staging source.

The audit branch and `main` are materially divergent (the inspected comparison reports 246 commits ahead and 1 behind). The HRIS feature consolidation branch `feature/hris-gap-integration` is also divergent from the audit branch (5 commits ahead and 246 behind in the comparison). Therefore, do not merge either branch wholesale or assume the feature branch is a safe fast-forward. Port or cherry-pick individual feature changes only after reviewing their dependencies, migrations, and overlapping files.

Relevant existing draft feature PRs:
- #63 Learning & Development
- #64 ATS and probation workflows
- #65 Benefits and performance workflows
- #66 Employee Relations and saved report builder
- #67 consolidated HRIS feature-gap work

Security fixes #59 and #60 were merged into the audit branch, not directly into `main`. Preserve and verify those tenant-scoped payroll and offboarding protections during integration. PR #58 is merged into `main`; verify the current audit baseline contains the intended approval protections before treating it as included.

## 2. Employee 201 — current repository baseline

Inspection of the staging integration baseline shows that the Employees app already contains:
- Core employee identity, contact, organization, department, position, manager, employment type, and employment status fields.
- Employment lifecycle dates and a separate employment-history model.
- Employee assignment records.
- Employee document metadata and a private document download endpoint.
- Tenant-scoped employee directory and profile APIs.
- HR-only lifecycle mutation permission checks and audit events.
- Existing tests for HR access, employee self-service, tenant isolation, document downloads, and lifecycle changes.

The current directory page is a read-only active-workforce table. The current Employee profile API exposes basic employee fields, lifecycle history, and document metadata, but there is no complete HR-facing Employee 201 dossier with structured family/dependent, education, prior employment, qualifications, and section-level record maintenance workflows.

## 3. Employee 201 target capability

Create a dedicated HR-facing Employee 201 dossier, reachable from the employee directory. It should be organized into sections/tabs and retain one authoritative employee identity record.

### Core sections
1. **Personal information:** existing legal/preferred name, date of birth, contact details, address, and emergency contact; add completeness indicators and controlled edit history.
2. **Employment information:** employee number, hire date, employment type, department, position, reporting manager, work location/assignment, probation and regularization dates, status, and employment history.
3. **Family and dependents:** relationship, name, date of birth, contact, dependency status, and optional dependent designation. Do not expose these records in the general employee directory.
4. **Education:** institution, qualification, field of study, completion status, and dates.
5. **Previous employment:** employer, position, dates, and a concise HR-entered description. Avoid collecting unnecessary sensitive details.
6. **Government and statutory records:** store only the minimum necessary metadata and masked identifiers by default. Do not introduce plaintext government ID, tax, social insurance, or bank account storage. Any full identifier storage requires an approved encryption-at-rest design, key management, masking, and access audit before implementation.
7. **Documents and credentials:** reuse the existing private EmployeeDocument storage/access pathway; add document categories, issue/expiry tracking, required-document status, and credential/certification metadata without creating public URLs.
8. **HR notes and record changes:** separate confidential HR-only notes from employee-visible profile data; log who changed what and when without copying sensitive field values into audit metadata.

### Role and privacy rules
- HR users with `manage_employees` may view and maintain Employee 201 records within their selected active organization.
- Users with only `view_employees` may see directory-safe fields only; no family, government, banking, confidential notes, or private documents.
- Employees may view only their own approved self-service sections. HR-only notes and investigation/disciplinary material are never exposed through the employee profile API.
- Managers and SMEs receive no Employee 201 access by implication. Their existing workforce permissions remain unchanged.
- All queries must be organization-scoped and return not-found for cross-tenant object IDs.
- Mutations must be validated, transactional where multiple records change, and audited. Audit metadata must not contain ID numbers, bank details, medical details, document contents, or confidential notes.
- Private uploads must continue through validated private storage and authorized streaming; no direct storage URLs in API responses.

## 4. Proposed implementation sequence

1. [x] Add structured Employee 201 models for family/dependent records, education, previous employment, and qualifications, each linked to the existing Employee record.
2. [x] Add a new migration with employee indexes, date validation in model clean methods, and nullable defaults where appropriate. Do not alter or rewrite existing employee history.
3. [x] Add tenant-scoped HR-only read/create/update/archive APIs guarded by `manage_employees`; self-service and general directory viewers are denied.
4. [x] Add an HR Employee 201 dossier page with family, education, previous employment, and qualifications sections, create forms, archive controls, and loading/error/empty states. Inline editing remains to be added.
5. [x] Link directory rows to the Employee 201 dossier using safe DOM text rendering. Directory search/filter remains outstanding.
6. Extend admin registration only where it is useful; keep sensitive sections out of broad list displays and search indexes.
7. [ ] Add and execute tests for HR CRUD, employee self-read, manager/SME denial, cross-tenant denial, malformed inputs, invalid date ranges, audit rollback, and private-document authorization. Initial Employee 201 regression tests have been added; CI result is pending.
8. Add privacy/data-retention guidance and document export only after export authorization and redaction rules are tested.

## 5. Acceptance criteria

- HR can locate an employee and open a complete, sectioned Employee 201 dossier.
- HR can create, edit, and archive supported family, education, prior-employment, and qualification records.
- All records are scoped to the selected organization; cross-tenant IDs do not disclose existence.
- Employee self-service exposes only explicitly approved fields and records.
- General directory viewers, managers, and SMEs cannot read restricted Employee 201 sections.
- Every protected mutation produces an audit event in the same transaction; audit failure rolls back the mutation.
- Sensitive values never appear in URLs, ordinary logs, audit metadata, or unmasked general-purpose exports.
- Existing employee directory, lifecycle, documents, attendance, payroll, leave, and offboarding behavior remains regression-tested.
- Migrations are checked for drift and tested against PostgreSQL before staging deployment.

## 6. Release and rollback safeguards

- Keep this PR in draft while implementation and review are incomplete.
- Do not merge into `main`.
- Do not deploy this branch automatically; the staging service currently has auto-deploy disabled.
- Before any staging migration, confirm a current staging backup, migration plan, and rollback approach. Schema rollback must be reviewed for data-loss risk.
- Production remains locked until staging functional acceptance, security review, and backup/restore verification are complete.

## 7. Current verification status

- Branch creation from the staging audit branch: completed.
- Repository baseline inspection: completed for employee models, views, URL routing, admin, directory template, and employee tests.
- Employee 201 foundation: models, migration, tenant-scoped APIs, HR dossier page, create/edit/archive controls, directory link, admin registration, and initial access/validation tests added. Directory filters and final test execution remain outstanding.
- Automated tests for this new module: added to the branch but not yet executed or verified.
- Staging deployment and database migrations: not performed.


## Learning & Development integration update

The first feature area has now been selectively ported from the consolidated feature branch into this staging integration branch:
- Tenant-scoped course and competency catalog.
- Training sessions, employee self-enrollment, manager nominations, HR approval, capacity-aware waitlisting and FIFO promotion.
- Completion records, competency awards, and certificate issuance metadata.
- HR/admin and employee-facing training views, tests, and navigation.
- Role permissions are explicitly extended for training administration, self-service, and manager nomination.

The port is isolated to the new `apps.training` app plus settings, URL registration, role permissions, and shared navigation. It does not copy the feature branch's broad changes to payroll, attendance, operations, reports, or existing talent workflows. Current-head CI is required before this port is considered accepted.

Not included: assessment question banks, downloadable certificate files, reminders, external LMS integrations, or a verified staging user experience.
