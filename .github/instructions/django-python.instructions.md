---
applyTo: "**/*.py"
---

# BizFlow Python and Django instructions

Follow the installed Django version and existing project conventions. Inspect adjacent models, views, serializers, forms, URLs, services, and tests before changing behavior. Prefer explicit permission checks and organization-scoped querysets. Validate input server-side and use transactions for multi-record state changes where required. Avoid N+1 queries and preserve existing API contracts unless the task explicitly changes them.

Add regression tests for authorization, tenant boundaries, validation, and failure paths. Keep migrations small and review generated operations. Do not use raw SQL or bypass model validation without a documented reason. Never hardcode secrets or demo credentials.
