# BizFlow HRIS — Agency Closure Plan
Last verified: 2026-12-02 (UTC)
Scope: staging stabilization and CEO demo readiness
Production: LOCKED — no production deployment or production data changes authorized

## Repository integration and CI evidence

The following reviewed pull requests were merged into the staging audit branch only. None of these merges targets `main` or `release/production-hardening`.

| PR | Scope | Result |
|---|---|---|
| #56 | Manager scheduling scope, approval decision integrity, payroll disbursement authority | Merged; merge commit `c7db9357f0b25ef6c625cfbb0b144ae8a053904d` |
| #59 | Payroll summary uses explicitly selected tenant | Merged; merge commit `62aea084e8effcea4e4f7430437a2e88227a4c5f` |
| #60 | Offboarding membership revocation and inactive employee access restrictions | Merged; merge commit `4e4b5d76111af17e38501d08737d1b346ad0ab0d` |
| #61 | Read-only S3 storage connectivity and signed-URL generation probe | Merged; merge commit `8a5079ac5047470ac5ace40ebc49f5fb7e7cb705` |

CI evidence:
- Run `46779823425` passed on the integrated hardening branch after #56, #59 and #60: Django system checks, migration drift and full automated tests.
- Run `46779997131` passed on PR #61: Django system checks, migration drift and full automated tests.
- The merge commit for #61 has no file differences from the tested PR #61 head; the tested source tree is therefore the current staging audit branch code tree.
- The branch received documentation-only commits after the successful code-tree CI. Its latest head is a documentation-only descendant of the deployed commit; the only file changed since deployment is this closure-plan document.
- Earlier independent PR runs remain recorded in GitHub for #42, #56, #57, #58, #59 and #60.

Current PR state:
- PR #42 remains open and draft, targeting `release/production-hardening`. It has **not** been merged. Its head has advanced only through documentation updates since the code tested and deployed.
- PR #43 was closed as superseded by the refreshed and tested PR #61.
- PRs #57 and #58 remain open/draft on a separate `codex/**` branch chain. They target `main` / each other and are 211 commits behind the current staging audit branch. They were not retargeted or merged because doing so would require a separate conflict-aware port and security review. Their potentially unique tenant, employee self-service and approval changes remain to be reconciled against current code.

## Render staging deployment — current

- Service: `bizflow-hris-staging`
- URL: https://bizflow-hris-staging.onrender.com
- Service ID: `srv-dc3mrbdg1s2s73c3c51g`
- Workspace: `tea-dak9srlg1s2s73bibr3g`
- Plan: Free; region: Singapore.
- Linked branch: `audit/leave-authorization-hardening-2026-11-24`.
- Auto-deploy: OFF. Deployment was manually triggered after CI passed.
- Latest deployment: `dep-dc7mgjc0916s73euth5g`, status **LIVE**, commit `e5aae609354fb5040421930534692bc761631f94`.
- The only difference between the deployed commit and the current branch head is this documentation file; application code is unchanged.
- Build succeeded; `manage.py check --deploy` reported two warnings: `security.W005` (HSTS include-subdomains disabled) and `security.W021` (HSTS preload disabled). Do not enable these blindly; confirm all relevant subdomains are HTTPS-only and review preload implications first.
- Migration command reported `No migrations to apply.`
- Static collection reported 2,181 files copied and 2,085 post-processed.
- Gunicorn started and listened on `0.0.0.0:10000`.
- Render health endpoint `/ready/` returned HTTP 200; homepage GET returned HTTP 200.
- No error-level or HTTP 5xx logs were observed in the immediate post-deploy verification window.
- Public web retrieval from this verification session could not fetch the staging URL. Browser-level acceptance is still outstanding.

## Storage probe scope

The read-only command `python manage.py check_private_storage`:
- Confirms the configured S3 backend and bucket name.
- Calls `HeadBucket` and generates a short-lived presigned URL for a deliberately nonexistent object key.
- Does not read, upload, change, delete, print, or request an object URL.
- Does **not** prove anonymous/public access is denied, validate signed URL expiry against the provider, or replace end-to-end employee-document authorization testing.
- The command and unit tests are merged and CI-green. The command has not been executed against staging because the current Render Free service has no shell access.

## CEO-demo acceptance still required

1. Browser-test the deployed site using demo accounts for HR, SME, manager, CEO and employee.
2. Verify login, role navigation and server-side denial of restricted actions.
3. Test time-clock camera permission, clock-in/out, duplicate clicks, slow network, failed uploads and no-refresh UI state.
4. Separately test storage anonymous denial, signed URL expiry and authorized employee-document access using a non-sensitive test object. The connectivity probe alone is not enough.
5. Complete one representative lifecycle scenario from onboarding through attendance, leave, payroll review and offboarding.
6. Verify demo employee counts, payroll period states, pending leave and other seeded scenarios without destructive reseeding.
7. Review responsive layouts, validation, empty, error, loading and success states.
8. Record redacted evidence and actual outcomes. A readiness endpoint alone is not acceptance.

## Production blockers — do not waive

### Payroll and Philippine compliance
- Independently validate SSS, PhilHealth, Pag-IBIG, BIR withholding, minimum-wage-earner treatment, overtime, holiday premiums, night differential and 13th-month pay against current official sources and obtain qualified Philippine payroll review.
- Final pay remains preview-only, uses a hard-coded 22-day divisor and caller-supplied amounts/days, and lacks persisted case management, maker/checker approval, payment state, audit lifecycle and offboarding integration.
- Complete and independently validate adjustment, loan schedule/settlement, final-pay, year-end tax, statutory remittance and payment audit workflows.
- Keep processing/approval fail-closed until payroll confidence is READY and calculations have qualified review.

### Security, privacy and recovery
- Complete tenant isolation and IDOR testing across all HR, payroll, reports, documents, ESS, scheduling and export endpoints.
- Verify active membership, role scope, self-approval prevention, maker/checker/payment separation, concurrency and audit rollback.
- Verify private bucket policy, object-level authorization, signed URL expiry, retention and access logging.
- Complete database backup/restore and object-storage recovery drills.
- Review secret rotation, session security, CSRF, CORS, throttling, security headers and webhook verification.
- Review and safely reconcile the separate PR #57/#58 changes.

### Operations
- Configure and test an email provider, retries, bounce handling and notification idempotency.
- Verify Redis TLS, failure behavior and capacity/eviction policy.
- Verify scheduled jobs, background work, monitoring and actionable alerts.
- Confirm subscription/payment integration and webhook settings before enabling billing.

## Rollback and release controls

- Keep production service, database, storage and secrets isolated from staging.
- Before any production release, require a verified restorable database backup, storage recovery plan, known-good application commit, migration rollback strategy, monitoring and named release approver.
- Do not run destructive migrations, reseed business data, rotate production secrets, or trigger a production deploy as part of staging work.
- Production release requires a separate explicit authorization after all gates are evidenced.

## Current recommendation

**The consolidated hardening branch is CI-green and the new version is live in staging. The service is healthy at the Render readiness endpoint, but CEO demo acceptance is not complete until browser UAT and storage privacy checks are performed.** Production is not ready and remains locked.
