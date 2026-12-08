---
applyTo: "**/templates/**/*.html,**/static/**/*.js,**/static/**/*.css"
---

# BizFlow frontend instructions

Follow existing Django template blocks, shared layouts, static asset conventions, and established design tokens. Do not add duplicate CSS frameworks or unrelated redesigns. Keep forms accessible with labels, keyboard navigation, visible focus, and clear validation. Implement loading, empty, error, success, and permission-denied states where applicable. Treat client-side controls as presentation only; the backend must enforce permissions and validate every mutation. Avoid rendering confidential HR/payroll information unless the current server response is authorized.
