# BizFlow development instructions

## Project
- Django HRIS. Read `README.md`, `docs/CONTRIBUTING.md`, and the relevant module documentation before changing behavior.
- Use the existing project structure and dependencies. Do not add a dependency without a concrete need.
- Treat employee, payroll, authentication, tenant, and billing data as sensitive.

## Workflow
- Work on a short-lived feature, fix, or documentation branch. Never develop directly on `main`.
- Keep each change focused and reviewable. Open a pull request to `main`; do not merge without review and passing CI.
- Before switching machines, check `git status`, commit or safely stash intended work, and push the branch. On the other machine, fetch and pull that branch before editing.
- Do not have two machines edit the same branch/files at the same time. For independent work, use separate branches and separate pull requests.
- Never force-push shared branches or rewrite published history.

## Local environment
- Follow the setup commands in `README.md` and `docs/CONTRIBUTING.md`.
- Create a separate `.venv` and local `.env` on each computer. Never sync either directory/file through Git.
- Keep local SQLite databases and uploaded/private files local; never commit database files, dumps, employee data, or secrets.
- Use `.env.example` as a template only. Obtain credentials through the approved secret manager/dashboard; never paste secrets into chat, issues, commits, or logs.

## Verification
- For behavior changes, add or update a regression test first.
- Run `python manage.py check`, `python manage.py test`, and `python manage.py migrate --check` as applicable; follow the module-specific testing guidance.
- For model changes, review generated migrations and test migration behavior.
- Do not claim a test passed unless it was executed and its result observed.
- Record manual test steps and actual results in the pull request.

## Safety
- Staging is the only permitted deployment target for demo work. Production deployment, production data changes, destructive migrations, secret changes, and billing/permission changes require explicit approval.
- Never run demo seed commands against production or real employee data.
- Preserve tenant isolation and server-side permission checks. Test authorized, unauthorized, and cross-organization cases for access-controlled changes.
- Prefer the smallest maintainable change. Do not add speculative abstractions or unrelated refactors.
