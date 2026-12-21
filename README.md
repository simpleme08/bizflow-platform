# BizFlow HRIS

BizFlow is a Django-based, Philippine-focused HRIS for small and mid-sized organizations. It combines employee records, lifecycle management, scheduling, timekeeping, attendance, leave, payroll, employee self-service, HR operations, talent workflows, reporting, and SaaS billing.

## What is included

- Multi-tenant organizations and organization memberships
- Role-based access control and audit events
- Employee master data, lifecycle history, assignments and documents
- Scheduling, clients/sites, shifts and lifecycle-aware workforce operations
- Employee time clock and HR attendance correction/import workflows
- Atomic Excel `.xlsx` timekeeping import
- Leave balances, requests and approvals
- Payroll periods, salary/wage data, adjustments, loans and final pay
- PDF payslips and statutory/remittance reporting exports
- Employee self-service and HR Hub
- Learning & Development: courses, sessions, enrolments, manager nominations, waitlists, competencies and certificate metadata
- Recruiting, onboarding, performance, benefits and offboarding
- HR Operations: policies, acknowledgements, announcements, approvals, profile changes, compensation, projects/timesheets and connector metadata
- SaaS plans, employee limits and PayMongo recurring billing integration
- Production health/readiness endpoints and Render deployment configuration

## Documentation

Start here:

1. [Product guide](docs/PRODUCT.md)
2. [Setup and configuration](docs/SETUP.md)
3. [Architecture and API map](docs/ARCHITECTURE_AND_API.md)
4. [API reference](docs/API.md)
5. [Roles and access](docs/ROLES_AND_ACCESS.md)
6. [Operating workflows](docs/WORKFLOWS.md)
7. [Payroll and Philippine compliance](docs/PAYROLL_AND_COMPLIANCE.md)
8. [SaaS billing and PayMongo](docs/BILLING.md)
9. [Security model](docs/SECURITY.md)
10. [Testing strategy](docs/TESTING.md)
11. [Operations and release procedure](docs/OPERATIONS.md)
12. [Production launch runbook](docs/production-launch.md)
13. [Master project checklist](docs/master-checklist.md)
14. [HR demo readiness](docs/DEMO_READINESS.md)
15. [Privacy and data retention](docs/PRIVACY_AND_DATA_RETENTION.md)
16. [First-customer acceptance test](docs/FIRST_CUSTOMER_ACCEPTANCE_TEST.md)
17. [Production operations](docs/PRODUCTION_OPERATIONS.md)
18. [Contributing](docs/CONTRIBUTING.md)

## Technology

- Python 3.11+
- Django 5.x
- Django sessions/authentication and CSRF protection
- PostgreSQL for hosted/shared environments; SQLite for local evaluation
- AdminLTE static assets
- ReportLab for PDF payslips
- OpenPyXL for Excel timekeeping import
- WhiteNoise for static files
- Gunicorn for production application serving
- PayMongo for recurring SaaS subscriptions

## Local setup (Windows)

From PowerShell at the repository root:

```powershell
.\scripts\setup_local.ps1
.\scripts\run_local.ps1
```

The first command prepares a local-only SQLite environment, backs up an existing local database before migrations, and runs Django checks and tests. The second starts the server with local-only settings and does not repeat setup. It does not seed demo data. Open `http://127.0.0.1:8000/`.

The local setup script does not modify Render, Supabase, or production configuration. Use PostgreSQL for shared, staging, and production environments.

## Demo data

For a disposable local database, set `BIZFLOW_DEMO_PASSWORD` in the local `.env` file (never commit it), then run:

```powershell
.\scripts\seed_local_trial_demo.ps1
```

This local-only command builds on `seed_demo`, adds a manager employee profile with three direct reports, and prepares the September 2026 walkthrough: September 1–15 payroll is approved, September 16–30 payroll remains open/draft with weekday attendance, and pending leave requests are included. The `demo_employee` account has an active shift assignment and no current-day attendance record for live clock-in/out testing. The training demo includes a completed certificate/competency record, a capacity-limited session, and an open session for employee self-enrolment. The PowerShell wrapper forces local-only settings, creates a consistent pre-seed SQLite backup, and resets only the verified demo accounts to the password configured in `.env` so sign-in is predictable. Non-demo accounts are not changed. It refuses production mode, remote database hosts, and a default organization containing non-demo employee data. The seed runs in one transaction.

Use only a disposable local database. The setup script backs up an existing SQLite database before migrations, but a backup does not make it safe to seed a database containing real HR records.

## Timekeeping import

HR, Super User, and Django superuser accounts can use the Attendance import. Download the in-app template and preserve this exact header order:

```text
Employee Number | Attendance Date | Time In | Time Out | Status | Remarks
```

Upload `.xlsx` only. Supported statuses are `PRESENT`, `ABSENT`, `LEAVE`, and `HOLIDAY`. Validation occurs before the workbook is committed so an invalid workbook does not partially update attendance.

## Health endpoints

- `GET /health/` — process availability
- `GET /ready/` — database **and shared-cache** readiness; returns HTTP 503 when either dependency is unavailable

## Production

Production requires PostgreSQL, HTTPS, a real `DJANGO_SECRET_KEY`, exact allowed hosts/CSRF origins, managed secrets, backups, monitoring, email delivery, PayMongo live configuration, and a tested restore procedure.

The included `render.yaml` runs migrations, verifies migration consistency, runs Django deployment checks and collects static assets during deployment. It uses `/ready/` as its health check and can provision the explicitly configured production HRIS role accounts idempotently without resetting existing passwords unless that reset flag is deliberately enabled.

A free Render service is suitable for demonstration only; production should use infrastructure appropriate for availability, persistent storage, backups and monitoring.

See [docs/production-launch.md](docs/production-launch.md) for the complete go-live gate.

## Compliance and responsibility

The payroll module provides Philippine payroll/compliance foundations and reporting workflows. It is not a substitute for current government rules, professional payroll/tax advice, legal review, or government filing systems. Verify effective-date and region-specific rules before every production payroll cycle.

## Security

Never commit secrets, credentials, customer data, production database dumps or provider keys. All sensitive features must enforce permissions and tenant scope on the server. See [docs/SECURITY.md](docs/SECURITY.md).