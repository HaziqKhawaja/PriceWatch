# Deploying PriceWatch

Topology: Vercel (static frontend, rewrites `/api/*`) to Fly.io (one API machine running uvicorn and the scheduler) to Neon (Postgres 16). See SPEC.md section 17.

The API must run as exactly one machine. The scheduler runs in-process and the login/register rate limits are in memory, so a second machine would duplicate jobs and split the counters.

## 1. Prerequisites

- `flyctl` installed and logged in: `fly auth login`
- A Vercel account with access to this GitHub repository
- A Neon account

## 2. Neon (database)

1. Create a project: Postgres 16, region nearest your Fly region (AWS us-east-2 for Fly `yyz`).
2. Copy the **direct** connection string, not the one with `-pooler` in the host.
3. Convert it to the SQLAlchemy form and keep `sslmode=require`:

   ```
   postgresql+psycopg://<user>:<password>@<endpoint>.neon.tech/<db>?sslmode=require
   ```

Neon suspends idle compute, so the first request after a quiet period can be slow.

## 3. Fly.io (API)

From the repo root:

```sh
fly apps create pricewatch-api-prod       # name must match `app` in fly.toml
fly secrets set \
  JWT_SECRET="$(openssl rand -hex 32)" \
  DATABASE_URL='postgresql+psycopg://...?sslmode=require' \
  ADMIN_EMAIL='you@example.com' \
  ADMIN_PASSWORD='a-long-unique-password'   # at least 12 characters
# optional: fly secrets set BESTBUY_API_KEY=...
fly deploy --ha=false
fly scale count 1
fly status
curl https://<app>.fly.dev/health
```

App names are global across Fly (`pricewatch-api` was already taken). If you pick another name, change `app` in `fly.toml` and the rewrite destination in `frontend/vercel.json` to match. Using `fly apps create` rather than `fly launch` keeps the committed `fly.toml` unchanged.

In production the API refuses to start if the settings are unsafe (short or default `JWT_SECRET`, non-secure cookies, weak admin password, the compose default database URL, scraper or webhook host exemptions). `fly logs` lists every problem.

## 4. Vercel (frontend)

1. Import the GitHub repo as a new project.
2. Set **Root Directory** to `frontend` and the framework to Vite (`vercel.json` already sets build command `npm run build` and output `dist`; Node 22 comes from `engines` in `package.json`).
3. Confirm the `/api/:path*` rewrite in `frontend/vercel.json` points at your Fly app.
4. Set the production branch to `main` and deploy.

## 5. Smoke test

- `curl https://<app>.fly.dev/health` returns OK.
- Open the Vercel URL and log in as the admin account.
- Add a real product URL from a supported store.
- `fly logs` shows a scheduler tick.
- `curl -I https://<project>.vercel.app/` shows `Content-Security-Policy`, `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options` and `Strict-Transport-Security`.
- `/docs` and `/openapi.json` return 404 on the API.

## 6. Operations

**Routine deploys.** Backend: `fly deploy` (still `--ha=false` if Fly would otherwise add a machine). The release command runs `alembic upgrade head` first; a failed migration aborts the deploy. Frontend: Vercel deploys on every push to `main`.

**Rollback.** Backend: `fly releases`, then `fly deploy --image registry.fly.io/<app>:<tag>` using the tag of a previous release. Frontend: in Vercel, open an earlier deployment and choose "Promote to Production" (Instant Rollback).

**Logs.** `fly logs` (add `-a <app>` outside the repo directory).

**Restore.** Use the Neon console: restore to an earlier point in time or create a branch from one, then point `DATABASE_URL` at it with `fly secrets set`. Free-tier restore windows are short.

**Rotate `JWT_SECRET`.** `fly secrets set JWT_SECRET="$(openssl rand -hex 32)"`. This restarts the machine and logs everyone out.

**Close sign-ups.** `fly secrets set REGISTRATION_ENABLED=false` (and `true` to reopen). The admin account is still seeded from `ADMIN_EMAIL`/`ADMIN_PASSWORD`.

## 7. Not automated

CI does not deploy the backend; `fly deploy` is manual. Vercel deploys the frontend on push.
