# TripSphere Vercel frontend

This is a Next.js frontend deployed separately from the shared FastAPI backend.

## Vercel project

- Root directory: frontend/tripsphere
- Framework preset: Next.js
- Node.js: 24.x
- Build command: npm run build

## Required server-side environment variables

- TRIPSPHERE_API_URL: the backend deployment origin, for example https://tripsphere-api.example.vercel.app
- TRIPSPHERE_AUTH_SECRET: the same random HMAC secret configured as APP_AUTH_SECRET on the TripSphere API project. Store as a sensitive Vercel variable. Never prefix it with NEXT_PUBLIC_.

The browser receives only an HttpOnly session cookie. Next.js signs backend bearer tokens server-side and proxies requests through /api/backend/v1/*.

## Demo-only constraints

The persona selector is not a production identity provider. It demonstrates server-derived roles/scopes for synthetic ACME/Globex tenants. Use an OIDC identity provider before real customer data or real transactions.

The current domain runtime uses the shared SQLite store. Vercel serverless instances and their temporary filesystem are ephemeral; inventory and reservations are not durable across cold starts or deployments. Payments are sandbox simulations. Do not treat this preview as a production booking system.
