# BizFlow HRIS — Agency Closure Plan
Last verified: 2026-12-02 (UTC)
Scope: staging stabilization and CEO demo readiness
Production: LOCKED — no production deployment or production data changes authorized

## Verified repository and CI state

All pull requests below are open and unmerged. A green CI run is evidence for the tested commit only; it is not a code review, merge approval, staging acceptance, or production release approval.

| PR | Branch | Base | Current head | CI |
|---|---|---|---|---|
| #42 | audit/leave-authorization-hardening-2026-11-24 | release/production-hardening | e44f4f431d0333e439f267aa175e3e0ec04330ba | Passed (run 46530048283) |
| #56 | audit/manager-scheduling-scope-2026-12-01 | PR #42 branch | d9dfc50492f2ea0efbe6acd42af391bbfc587238 | Passed (run 46650262478) |
| #57 | codex/audit-sprint | main | b8264cdcfa01a4fd0176a21fbbfd5e21bfb8376e | Passed (run 46643635949) |
| #58 | codex/audit-sprint-followup | PR #57 branch | bad20cd0ccf6e76b040deaf92d66084d4ffa5afd | Passed (run 46655605249) |
| #59 | audit/payroll-summary-selected-tenant-2026-12-01 | PR #42 branch | e32deaf79ab591e81018cbab17252140db98a187 | Passed (run 46650602619) |
| #60 | audit/offboarding-access-revocation-2026-12-01 | PR #42 branch | 12198fbb5733c1467f082423f403e572d4ed1967 | Passed (run 46655833116) |
| #43 | audit/staging-private-storage-probe-2026-11-26 | PR #42 branch | 428ff18c19c6db2c04bfa750abe1e7c9f1ebeeb6 | No workflow run found |

## Staging runtime observation

- Render service: bizflow-hris-staging
- URL: https://bizflow-hris-staging.onrender.com
- Service ID: srv-dc3mrbdg1s2s73c3c51g
- Free plan; auto-deploy is disabled.
- Configured branch: audit/leave-authorization-hardening-2026-11-24
- Latest listed live deployment: dep-dc6onc95efls73acmk2g, commit 15883f6ba26ef36c27ae79f9690e39cfb9f12b85.
- PR #42 current head is e44f4f431d0333e439f267aa175e3e0ec04330ba; therefore the current PR head is not the commit confirmed as deployed.
- Render logs in the inspected 2026-12-01 21:00Z–2026-12-02 00:00Z window showed repeated /ready/ HTTP 200 requests and no error-level or HTTP 5xx entries.
- Public web fetch of the staging URL was unavailable in this verification session. The Render log observation is not a full external browser test.

## Pull-request integration constraints

- PRs #56, #59 and #60 are separate branches based on the PR #42 branch. They are not yet part of the #42 head.
- PR #58 is stacked on PR #57, and PR #57 targets main. This chain is separate from the #42/release-production-hardening chain.
- PR #43 is also based on #42 and has no associated CI run found.
- Do not merge these branches blindly or retarget them without reviewing overlapping changes and dependency order. In particular, the selected-tenant payroll summary fix in #59 should be compared with the tenant-scope work in #57.
- Required integration sequence: review each diff; reconcile overlaps; establish one agreed integration base; run full CI on the combined head; then obtain explicit merge approval. Do not deploy merely because CI passes.

## Remaining CEO-demo acceptance

1. Confirm the exact deployed commit after an approved staging deploy.
2. Browser-test HR, SME, manager, CEO and employee access with real demo accounts.
3. Verify login and role navigation, and check that restricted actions are denied server-side.
4. Run the time-clock camera flow: permission granted/denied, clock-in, clock-out, duplicate clicks, slow network, failed upload, no-refresh state.
5. Verify private attendance proof upload and signed download expiry using a non-sensitive test object; verify anonymous access is denied.
6. Complete one representative employee lifecycle scenario from onboarding through attendance, leave, payroll review and offboarding.
7. Confirm demo dates, payroll period states, pending leave records and employee counts without destructive reseeding.
8. Review desktop/mobile layouts, navigation, empty states, validation errors and loading/success states.
9. Record screenshots or redacted evidence and actual outcomes for each test.

## Production blockers — do not waive

### Payroll and Philippine compliance
- Payroll rule-set records currently provide effective-dated provenance, but the calculation engine is not yet demonstrably driven by all approved rule-set values.
- Independently validate SSS, PhilHealth, Pag-IBIG, BIR withholding, minimum-wage-earner treatment, overtime, holiday premiums, night differential and 13th-month pay against current official sources and obtain qualified Philippine payroll review.
- Final pay is currently a preview calculation only. It uses a hard-coded 22-day divisor and caller-supplied worked days and amounts. It does not persist a final-pay case, provide maker/checker approval, mark disbursement, or integrate with offboarding audit. Do not treat this as a production-ready final-pay calculation or workflow.
- Complete adjustment, loan schedule/settlement, final-pay, year-end tax, statutory remittance and payment audit workflows.
- Keep processing/approval fail-closed until payroll confidence is READY and independently validated.

### Security, privacy and recovery
- Complete tenant isolation and IDOR testing across all HR, payroll, reporting, scheduling, documents, ESS and export endpoints.
- Verify active membership, role scope, self-approval prevention, maker/checker/payment separation, concurrency and audit rollback behavior.
- Verify private bucket policy, object-level authorization, signed URL expiry, retention and access logging.
- Complete database backup/restore and object-storage recovery drills.
- Review secret rotation, session security, CSRF, CORS, throttling, security headers and webhook verification.

### Operations
- Configure and test an email provider, retries, bounce handling and notification idempotency.
- Verify Redis TLS, failure behavior and capacity/eviction policy.
- Verify scheduled jobs, background work, monitoring and actionable alerts.
- Confirm subscription/payment integration and webhook settings before enabling billing.

## Rollback and release controls

- Keep production service, database, storage and secrets isolated from staging.
- Before any production release, require a verified restorable database backup, storage recovery plan, known-good application commit, migration rollback strategy, monitoring and named release approver.
- Do not run destructive migrations, reseed business data, rotate production secrets, or trigger a production deploy as part of this closure work.
- Production release requires a separate explicit authorization after all gates are evidenced.

## Current release recommendation

**Staging stabilization remains in progress. Production is not ready.** The repository has multiple green CI branches, but the work is not yet integrated into one reviewed release candidate, the latest PR head is not confirmed deployed, and browser UAT, storage privacy verification, payroll validation, email delivery and recovery drills remain open.
