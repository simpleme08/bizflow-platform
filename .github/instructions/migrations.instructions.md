---
applyTo: "**/migrations/*.py"
---

# BizFlow database migration instructions

Review the current migration graph and neighboring migrations before editing. Keep migrations deterministic, reversible where practical, and compatible with the supported PostgreSQL deployment path. Consider existing tenant data, nullability, defaults, table locks, data volume, and deploy ordering. Do not put secrets or production data in migrations. Never execute migrations against production. Validate migration consistency and test forward behavior against PostgreSQL in CI or an isolated environment where available; document rollback limitations for irreversible data changes.
