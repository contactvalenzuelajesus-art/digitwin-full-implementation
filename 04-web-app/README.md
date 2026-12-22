# Option 4 — Web App Dashboard (Next.js 14 BFF)

All browser requests go exclusively to same-origin Next.js Route Handlers (`/api/auth/*`, `/api/worker/*`).
Tokens are stored strictly in `HttpOnly`, `SameSite=Lax` cookies (`Secure` in production) and never exposed to `NEXT_PUBLIC_*` browser bundles.

