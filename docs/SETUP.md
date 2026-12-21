# Setup and configuration

## 1. Prerequisites

Install:

- Python 3.11+
- Git
- PostgreSQL 15+ for shared/staging/production environments

SQLite is supported for local evaluation only.

## 2. Local Windows trial (recommended)

From the repository root in PowerShell, run the checked-in setup script:

```powershell
.\scripts\setup_local.ps1
```

It creates a virtual environment if needed, creates `.env` only when it does not already exist, installs dependencies, runs Django checks, backs up an existing `db.sqlite3` before migrations, applies migrations, and runs the automated test suite. It does **not** seed demo users or overwrite passwords.

To start the server later without repeating setup:

```powershell
.\scripts\run_local.ps1
```

You can also combine setup and server startup with `.\scripts\setup_local.ps1 -StartServer`.

Open `http://127.0.0.1:8000/`. The script explicitly selects development mode, SQLite, local filesystem uploads, local-memory cache, and console email for that PowerShell process. It ignores an inherited hosted `DATABASE_URL` when SQLite is explicitly selected. Render, Supabase, and production settings are not changed.

The script preserves an existing local `db.sqlite3` by copying it to the ignored `backups/` folder before migrations. It never runs a seed command. Only seed a disposable local database after confirming it contains no real HR records.

If `python` is not recognized, install Python 3.11 or newer and ensure the launcher is available.

## 3. Environment configuration

| Variable | Local | Hosted/production |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Unique local secret | Long random secret in secret store |
| `DJANGO_DEBUG` | `True` | `False` |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Exact hostnames only |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Usually empty/local | Exact HTTPS origins |
| `DB_ENGINE` | `sqlite` or `postgresql` | `postgresql` |
| `POSTGRES_*` | Only for PostgreSQL | Required |
| `POSTGRES_SSLMODE` | `prefer` | `require` or stronger |
| PayMongo variables | Test mode when needed | Live values in secret store |

Never commit `.env`, credentials, database dumps or provider secrets.

## 4. PostgreSQL

Example local configuration:

```dotenv
DB_ENGINE=postgresql
POSTGRES_DB=bizflow
POSTGRES_USER=bizflow_app
POSTGRES_PASSWORD=CHANGE_ME
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_SSLMODE=prefer
```

Use a least-privilege application database user. Run migrations before starting the application.

## 5. Supabase PostgreSQL

Create a Supabase project and copy the exact connection details from its **Connect** panel. For persistent Django hosting, use a Direct connection where IPv6/networking permits it; otherwise use the Supavisor Session Pooler connection appropriate to the host.

```dotenv
DB_ENGINE=postgresql
POSTGRES_DB=postgres
POSTGRES_USER=YOUR_SUPABASE_USER
POSTGRES_PASSWORD=YOUR_DATABASE_PASSWORD
POSTGRES_HOST=YOUR_SUPABASE_HOST
POSTGRES_PORT=5432
POSTGRES_SSLMODE=require
```

Never use the sample values literally. Use the current connection details supplied by the project.

## 6. Local trial demo data

The full local trial seed is restricted to development mode and a local database host. It refuses to reuse a non-demo employee record in the `default` organization.

Set a demo password in the local `.env` file:

```dotenv
BIZFLOW_DEMO_PASSWORD=use-a-private-local-demo-password
BIZFLOW_DEMO_RESET_PASSWORDS=False  # Default for direct command use; the PowerShell wrapper overrides this locally.
```

Do not paste the password into chat, commit it, or reuse a production password. Then run:

```powershell
.\scripts\seed_local_trial_demo.ps1
```

The wrapper forces local-only settings, creates a consistent SQLite backup in `backups/`, sets the demo-password reset flag, and invokes the transactional seed command. All verified demo accounts then use the `BIZFLOW_DEMO_PASSWORD` value from `.env`; unrelated accounts are not changed. It prepares the September 2026 scenarios:

- September 1–15: approved payroll period and approved payroll records.
- September 16–30: open payroll period and draft payroll records, with complete weekday attendance.
- Pending leave requests for the demo employee set.
- `demo_employee` has an active shift assignment and no current-day attendance record, so it is the designated account for live clock-in/out and photo-proof testing.
- Learning & Development includes a completed Workplace Safety course record for Juan, one limited-capacity session pre-enrolled by Maria, and one open session for `demo_employee`.
- The PowerShell wrapper sets the reset flag internally and applies the configured password to verified demo accounts on each local seed. This is intentional for predictable sign-in; non-demo accounts are not changed. The underlying management command preserves existing demo passwords when the reset flag is `False`.

Do not run this command against real employee data or a remote database. It does not deploy or change Render, Supabase, or production.

## 7. Render deployment

The repository includes `render.yaml`. Its production-oriented command sequence runs migrations and static collection before Gunicorn starts, and the service uses `/ready/` as the health check.

Configure at minimum:

- `DJANGO_DEBUG=False`
- generated `DJANGO_SECRET_KEY`
- exact `DJANGO_ALLOWED_HOSTS`
- exact `DJANGO_CSRF_TRUSTED_ORIGINS`
- PostgreSQL connection values
- PayMongo production/test configuration as appropriate

A free Render service is suitable for demonstration but is not an appropriate production HRIS hosting tier because availability and filesystem characteristics are limited. Use persistent PostgreSQL and production infrastructure with backups and monitoring.

## 8. First deployment verification

After deployment:

1. Open `/health/` and confirm HTTP 200.
2. Open `/ready/` and confirm HTTP 200 with database readiness.
3. Sign in with a controlled account.
4. Verify organization/membership scope.
5. Run the relevant smoke tests.
6. Confirm backups and monitoring before accepting real customer data.

## 9. Common problems

- **DisallowedHost:** fix `DJANGO_ALLOWED_HOSTS`.
- **CSRF failure:** fix `DJANGO_CSRF_TRUSTED_ORIGINS`.
- **Database refused:** verify host/user/password/port/SSL mode.
- **Static files missing:** run `collectstatic` and inspect WhiteNoise deployment.
- **Migration failure:** restore the database, inspect migration history, and fix dependencies before deploying application code.
- **PayMongo failures:** verify environment mode, plan identifiers, API credentials and webhook signing secret.
