# PriceWatch

PriceWatch is an e-commerce price and stock tracker built with FastAPI, SQLAlchemy, Postgres, and Pandas. Users submit product URLs, a scheduler scrapes them periodically, and every scrape is stored as a price snapshot. The API exposes history, Pandas-computed trends, CSV export, and per-user watches that raise notifications (stored in the database and optionally POSTed to a webhook). A React web app (watchlist, price charts, alerts) sits on top of the API. It ships with three mock retailers so everything runs locally without touching real sites, and can also track real stores politely (see [Supported stores](#supported-stores)).

## Features

- Scheduled scraping (APScheduler, in-process) of three mock retailers with different markup styles, plus real stores: Shopify, Best Buy (API), any page with schema.org Product data, and best-effort Walmart and Target.
- Polite by design: obeys robots.txt, honest User-Agent, per-site rate limits, and backs off or stops when a site refuses.
- Retries with exponential backoff (1s, 2s, 4s), per-retailer rate limiting, and tracked scrape runs.
- Pandas analytics: outlier filtering, daily resampling, 7/30-day moving averages, summary stats.
- Alerts: price-below-target and restock notifications, stored in the DB and optionally delivered to a webhook or emailed (opt-in per watch, verified address only, over any SMTP provider).
- Product images: scrapers capture each product's image (structured data, Shopify, `og:image`); the API only exposes a signed same-origin `/api/v1/images/<token>` path, served by an SSRF-guarded, size-capped, cached proxy.
- Website discovery: paste a store's homepage, category or search page and PriceWatch lists the products it finds (Shopify `products.json`, then schema.org data on the page, then the product sitemap, so plain store homepages work), within a 20 s budget and at most 60 items. Items the budget couldn't price show "Price after adding". Pick some and they are watched in one request: priced items are seeded from the data already fetched, unpriced ones are created without a price and the scheduler prices them within a few minutes (no per-product scrapes while adding).
- Store name search: type a store name ("anker") in the discovery field and pick a suggestion. Suggestions come from stores already known to PriceWatch plus, optionally, Logo.dev brand search (`SITE_SUGGEST_PROVIDER=logodev`; its free plan requires showing "Logos provided by Logo.dev", which the web app does). Marketplaces, social sites and non-US/CA country domains are never suggested.
- Variant picker: for Shopify stores, a watched product gets a **Change variant** action (product page and watchlist row menu) that opens a side sheet to pick size, colour and so on, showing each variant's price and stock before confirming. Each variant is its own product, so the watch moves to the chosen variant and keeps its target price and alert settings (the price alert re-arms). It also fixes the "variant required" dead end: such products show **Pick a variant**.
- CSV export of raw or normalized price history.
- JWT authentication with `user` and `admin` roles: bearer tokens for API clients, httpOnly cookie sessions with CSRF protection and sliding renewal for the web app.
- Web frontend: React + TypeScript dashboard with a watchlist, price-history charts, watch editing, and an alerts inbox.
- Alembic migrations; Docker Compose for local dev; pytest with an 85% coverage gate.

## Quickstart

Requires Docker with Compose.

```sh
cp .env.example .env     # set JWT_SECRET, ADMIN_EMAIL, ADMIN_PASSWORD as you like
make up
```

Then open http://localhost:5173 for the web app (register an account, or sign in as the seeded admin), or http://localhost:8000/docs for Swagger UI. The API container runs `alembic upgrade head`, seeds the three retailers, seeds an admin user from `ADMIN_EMAIL` / `ADMIN_PASSWORD` (if that user does not already exist), and starts uvicorn on port 8000. Health check: `GET http://localhost:8000/health`.

Other exposed ports: Postgres on 5432, test Postgres on 5433, mock retailers on 8080, and Mailpit on 1025 (SMTP) and 8025. Email sent by the local stack (verification links, alert emails) is caught by Mailpit; read it at http://localhost:8025.

New products start with a single price point, so charts stay empty until scrapes accumulate. For a demo, backfill 90 days of synthetic history with `make seed-history` (dev only; see [Frontend](#frontend)).

## Walkthrough

All API routes are under `/api/v1`.

```sh
API=http://localhost:8000/api/v1

# 1. Register and log in (login is an OAuth2 password form; username is the email)
curl -s -X POST $API/auth/register -H 'Content-Type: application/json' \
  -d '{"email":"me@example.com","password":"s3cretpass"}'

TOKEN=$(curl -s -X POST $API/auth/login \
  -d 'username=me@example.com&password=s3cretpass' | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')
AUTH="Authorization: Bearer $TOKEN"

# 2. Add a product by URL (also creates a watch for you; response includes product id and watch id)
curl -s -X POST $API/products -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"url":"http://shopalpha.mock:8080/items/1001"}'

# 3. Set a target price and webhook on your watch (use the watch id from step 2)
curl -s -X PATCH $API/watches/1 -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"target_price":"119.99","notify_on_restock":true,"webhook_url":"https://example.com/hook"}'

# 4. Trends, history, and CSV (use the product id from step 2)
curl -s "$API/products/1/trends?days=30" -H "$AUTH"
curl -s "$API/products/1/history" -H "$AUTH"
curl -s "$API/products/1/history.csv?normalized=true" -H "$AUTH" -o product-1.csv

# 5. Notifications
curl -s "$API/notifications?unread=true" -H "$AUTH"
curl -s -X POST $API/notifications/1/read -H "$AUTH"
```

Mock product URLs have the form `http://<store>.mock:8080/items/<id>` with stores `shopalpha`, `betamart`, `gammagoods` and item ids `1001` to `1005`. The `.mock` hostnames are network aliases that resolve only inside the Compose network, which is fine because the API container does the scraping. From your host you can inspect the mock stores at http://localhost:8080 via `GET /stores/{store_key}/items` and `GET /stores/{store_key}/items/{item_id}`.

Adding a product that already exists reuses it and returns your existing watch, so use `PATCH /watches/{id}` to change its settings (`POST /watches` returns 409 for a product you already watch).

Admin routes need the seeded admin account: log in with `ADMIN_EMAIL` as the username.

## Supported stores

When you add a URL, the first matching strategy handles it:

| Store | How | Notes |
|-------|-----|-------|
| Mock stores (`shopalpha`, `betamart`, `gammagoods`) | Per-store parsers | Development and tests only. A fourth mock host, `deltashop.mock`, is Shopify-shaped and not seeded, so it exercises new-domain discovery |
| Best Buy | Official Products API | Needs `BESTBUY_API_KEY`; otherwise rejected with `api_key_required` |
| Amazon | None | Recognized but always rejected (`api_key_required`); Amazon pages are never scraped |
| Walmart, Target | HTML (JSON-LD, embedded JSON) | Best effort; expect frequent `blocked` status |
| Shopify stores | `/products/<handle>.js`, detected automatically | Pick a variant on the store page and paste that URL if prices differ |
| Any other site | schema.org `Product` data (JSON-LD or microdata) | A single USD price is required |

Prices must be in USD. A page that can't be read confidently is rejected with a specific reason instead of saving a possibly wrong price. If a store doesn't publish stock data, the price is tracked with unknown stock and restock alerts are unavailable for that product.

Try a URL without saving anything: `make check-url URL=https://store.example/products/thing`.

### Responsible scraping

PriceWatch only fetches product pages that users added, plus each site's `robots.txt`; it never crawls or follows links. It obeys robots.txt strictly (no override), sends an honest `User-Agent` that links to [docs/bot.md](docs/bot.md), spaces requests at least 5s apart per site (more if `Crawl-delay` says so), backs off on HTTP 429, and stops for a week on 403 or CAPTCHA pages (a retailer cooldown that an admin can clear with the unblock endpoint). It never uses proxies, headless browsers, or CAPTCHA solving. Some stores' terms forbid automated access even where robots.txt allows it; PriceWatch is designed for personal use at small scale, not as a public service against real retailers.

### Best Buy API key

1. Go to https://developer.bestbuy.com and choose **Get API Key**.
2. Create an account and accept the terms.
3. Verify your email address.
4. Copy the key from your dashboard into `BESTBUY_API_KEY` in `.env`.
5. Apply it with `docker compose up -d api`.

Approval can take some time, and personal email domains have reportedly been refused, so a work or custom-domain address may be needed. The key is never logged or shown in error messages.

## Endpoints

`GET /health` is outside the `/api/v1` prefix. List endpoints take `limit` (default 50, max 200) and `offset` and return `{items, total, limit, offset}`.

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | `/health` | none | DB connectivity check |
| POST | `/api/v1/auth/register` | none | Create a `user` account |
| POST | `/api/v1/auth/login` | none | OAuth2 password form, returns bearer token |
| GET | `/api/v1/auth/me` | user | Current user profile |
| POST | `/api/v1/products` | user | Add product by URL (scrapes immediately, creates watch) |
| POST | `/api/v1/discover` | user | List the products on a store page (`{"url": ...}`); results are cached for 15 minutes |
| POST | `/api/v1/discover/{discovery_id}/add` | user | Watch selected discovered products (`{"items": [{"key", "variant_id"}]}`, 1-60) |
| GET | `/api/v1/products` | user | List products (`retailer`, `in_stock` filters) |
| GET | `/api/v1/products/{id}` | user | Product detail |
| GET | `/api/v1/products/{id}/history` | user | Raw snapshots, newest first |
| GET | `/api/v1/products/{id}/trends` | user | Normalized series and stats (`days`, `include_outliers`) |
| GET | `/api/v1/products/{id}/history.csv` | user | CSV export (`normalized`, `days`, `include_outliers`) |
| GET | `/api/v1/watches` | user | Your watches |
| POST | `/api/v1/watches` | user | Watch an existing product |
| PATCH | `/api/v1/watches/{id}` | user | Update a watch (owner only) |
| DELETE | `/api/v1/watches/{id}` | user | Delete a watch (owner only) |
| GET | `/api/v1/notifications` | user | Your notifications (`unread=true` filter) |
| POST | `/api/v1/notifications/{id}/read` | user | Mark read (owner only) |
| GET | `/api/v1/admin/retailers` | admin | List retailers (with cooldown state: `blocked_until`, `block_reason`) |
| POST | `/api/v1/admin/retailers/{id}/unblock` | admin | Clear a retailer's block cooldown |
| POST | `/api/v1/admin/retailers` | admin | Create a retailer |
| PATCH | `/api/v1/admin/retailers/{id}` | admin | Update retailer (`active`, `rate_limit_seconds`, ...) |
| POST | `/api/v1/admin/scrape-runs` | admin | Trigger a scrape run now (202) |
| GET | `/api/v1/admin/scrape-runs` | admin | List past runs |

Errors return `{"detail": ...}`: 401 bad or missing token, 403 non-admin, 404 not found or not yours, 409 duplicate. `POST /products` failures use an object detail, `{"detail": {"code": "...", "message": "..."}}`: status 400 for problems you can act on (`invalid_url`, `unsafe_url`, `api_key_required`, `disallowed_by_robots`, `no_product_data`, `no_price`, `ambiguous_price`, `variant_required`, `unsupported_currency`, `offsite_redirect`, `unsupported_retailer`) and 502 for upstream failures (`blocked`, `fetch_failed`).

## Configuration

Loaded from the environment (and `.env`) by `app/config.py`. Defaults below are the code defaults; `.env.example` overrides some of them.

| Variable | Code default | Meaning |
|----------|--------------|---------|
| `DATABASE_URL` | `postgresql+psycopg://pricewatch:pricewatch@db:5432/pricewatch` | Main database |
| `TEST_DATABASE_URL` | `postgresql+psycopg://pricewatch:pricewatch@db-test:5432/pricewatch_test` | Test suite database |
| `JWT_SECRET` | `dev-insecure-secret` | HS256 signing key; `.env.example` uses `change-me`. Override outside local dev |
| `JWT_EXPIRE_MINUTES` | `60` | Token lifetime; cookie sessions renew themselves while in use |
| `SESSION_MAX_HOURS` | `168` | Absolute cookie-session lifetime; sliding renewal stops after this |
| `COOKIE_SECURE` | `false` | Adds `Secure` to session cookies; must be `true` behind HTTPS |
| `SCRAPE_INTERVAL_MINUTES` | `360` | Base interval between scrapes of one product |
| `BESTBUY_API_KEY` | empty | Enables Best Buy support (see [Best Buy API key](#best-buy-api-key)) |
| `SCHEDULER_ENABLED` | `true` | Set `false` to disable the scheduler (tests and CI do) |
| `SCRAPER_TIMEOUT_SECONDS` | `10` | HTTP timeout per scrape |
| `SCRAPER_MAX_RETRIES` | `3` | Retries on network errors and 5xx |
| `IMAGE_PROXY_MAX_BYTES` | `5242880` | Largest product image the `/api/v1/images/{token}` proxy will relay |
| `DISCOVERY_BUDGET_SECONDS` | `20` | Time budget for one website discovery |
| `DISCOVERY_MAX_ITEMS` | `60` | Most products one discovery returns, and one bulk add accepts |
| `DISCOVERY_CACHE_MINUTES` | `15` | How long discovery results stay available for bulk add |
| `DISCOVERY_RATE_LIMIT_PER_HOUR` | `10` | Discoveries per user per hour (cache hits don't count) |
| `SITE_SUGGEST_PROVIDER` | `none` | External store-name search: `none` (known stores only) or `logodev` |
| `SITE_SUGGEST_API_KEY` | empty | Logo.dev secret key (`sk_...`); required for `logodev` (startup fails in production without it). Never logged |
| `SITE_SUGGEST_RATE_LIMIT_PER_MINUTE` | `60` | Store searches per user per minute |
| `VARIANTS_RATE_LIMIT_PER_HOUR` | `30` | Live variant-list fetches per user per hour (cache hits don't count) |
| `SITE_SUGGEST_CACHE_HOURS` | `24` | How long external suggestions are cached per query |
| `ADMIN_EMAIL` | unset | Admin seeded at startup (skipped if unset) |
| `ADMIN_PASSWORD` | unset | Password for the seeded admin |
| `LOG_LEVEL` | `INFO` | Log level |
| `SMTP_HOST` | empty | SMTP server; empty disables email alerts. Compose sets `mailpit` for the api |
| `SMTP_PORT` | `587` | SMTP port (compose: `1025`) |
| `SMTP_USERNAME` | empty | SMTP login; skipped when empty |
| `SMTP_PASSWORD` | empty | SMTP password (secret, never logged) |
| `SMTP_SECURITY` | `starttls` | `starttls`, `ssl` (implicit TLS) or `none` (local Mailpit only; refused in production) |
| `SMTP_FROM` | `PriceWatch <alerts@localhost>` | From header; its domain must be verified with your provider |
| `SMTP_TIMEOUT_SECONDS` | `10` | Timeout for connecting and for each SMTP command |
| `APP_BASE_URL` | `http://localhost:5173` | Public origin of the web app, used for links in emails; must be https in production |
| `WEBHOOK_ALLOWED_HOSTS` | empty | Comma-separated hostnames exempt from the webhook private-address block (local testing only) |

The mock retailer service also reads `MOCK_TICK_SECONDS` (default 300): mock prices and stock change each time the tick window rolls over, so lower it to see price movement sooner. It is not in `.env.example`; set it in the `mock-retailers` service environment in `docker-compose.yml` if you want to change it.

## Architecture

```
app/
  main.py        FastAPI app, lifespan (starts scheduler), /health
  config.py      pydantic-settings
  db.py          engine and session
  scheduler.py   APScheduler scrape job
  seed.py        retailers + admin seeding (run by entrypoint)
  seed_history.py  dev-only demo price-history backfill (make seed-history)
  api/           deps (auth, admin guard) and routes/ (auth, email, products, history, watches, notifications, admin)
  models/        SQLAlchemy models: user, retailer, product, price_snapshot, watch, notification, scrape_run
  schemas/       Pydantic request/response models
  scrapers/      base interface, registry, shopalpha, betamart, gammagoods
  services/      auth, products, scraping, scrape_runs, rate_limit, analytics, alerts, webhooks, tokens, mailer, email_alerts
mock_retailers/  standalone FastAPI app serving the fake stores
frontend/        React web app (see Frontend below)
alembic/         migrations
tests/           pytest suite
```

**Mock retailers.** One container on port 8080 serves all three stores. The store is chosen from the `Host` header (`shopalpha.mock`, `betamart.mock`, `gammagoods.mock` are Compose aliases). Each store uses a different markup style: ShopAlpha embeds JSON-LD, BetaMart uses `data-*` attributes, GammaGoods uses plain CSS classes. Each has a matching scraper in `app/scrapers/`.

**Scheduler and scraping.** The scheduler scrapes each product about every `SCRAPE_INTERVAL_MINUTES`, skipping retailers that are inactive, in cooldown, or disallowed by robots.txt (counted as `skipped` in the run). Each product scrape fetches the page (retrying with backoff), parses it, inserts a snapshot, updates the product's current price and stock, and evaluates watches. Requests per domain are spaced by `retailers.rate_limit_seconds`. Each run is recorded in `scrape_runs` (attempted, succeeded, failed counts); a failure on one product does not abort the run.

**Analytics** (`app/services/analytics.py`, pure functions over a DataFrame): outlier filter (drop price <= 0; with 8 or more points also drop IQR outliers) then daily resample (last price per day, forward-filled) then 7- and 30-day moving averages then stats (current, min, max, mean, pct_change, all-time-low flag, vs 30-day average).

**Alerts** (`app/services/alerts.py`), evaluated after every snapshot for each active watch:
- Price drop: uses a per-watch `price_alert_active` flag. Fires once when the price is at or below `target_price` and the flag is off; the flag re-arms when the price rises above target or when `target_price` is changed via PATCH.
- Restock: fires when `notify_on_restock` is set and stock goes from out to in.
- Each trigger inserts a notification; if the watch has a `webhook_url`, a JSON payload is POSTed after commit (5s timeout, no retries). Delivery status is recorded on the notification and a webhook failure never fails the scrape.
- Email: a watch with `notify_by_email` also gets one email per notification, sent right after webhook delivery, only to the account's address and only once it is verified (registration emails a verification link; `POST /auth/verify-email/send` sends another, 3 per hour). Unverified accounts and servers without `SMTP_HOST` record the email as `skipped`; SMTP failures record `failed`. Every email carries an unsubscribe link and RFC 8058 one-click headers. Nothing is retried.
- Webhook URLs must point at public addresses. Loopback, private, link-local (cloud metadata), CGNAT and similar ranges are rejected with 422 when the watch is saved, and are checked again when the socket opens, against the exact IP the request connects to, which defeats DNS rebinding. Redirects are not followed. To test against a receiver on your machine, set `WEBHOOK_ALLOWED_HOSTS=host.docker.internal` in `.env`.

## Frontend

The web app lives in `frontend/`. The full design is in [FRONTEND_SPEC.md](FRONTEND_SPEC.md).

**Stack.** React 18, TypeScript, and Vite. Styling is Tailwind with shadcn/ui (Radix) components. Data loading uses TanStack Query, and API calls go through openapi-fetch with types generated from the backend's OpenAPI schema. Charts use Recharts, and forms use react-hook-form with zod. Tests use Vitest, Testing Library and MSW.

**Screens.**
- **Watchlist (home):** a table with 30-day sparklines, sorting, pause/resume and delete, plus an alert strip.
- **Product detail:** a price chart with the target line, a 7D/30D/90D/All range selector, stats, recent scrapes and CSV download.
- **Edit watch sheet:** target price, restock alerts, email alerts, webhook URL, active.
- **Alerts inbox:** a notification bell polls every 45 s and shows toasts for new alerts.
- **Login and register.**
- Light and dark themes.

**How it talks to the API.**
- In dev, Vite proxies `/api` to the API container. In production, nginx does the same, so the browser only ever sees one origin.
- Sign-in sets an httpOnly `pw_access` cookie. JavaScript never sees the token.
- Mutating requests echo the readable `pw_csrf` cookie in an `X-CSRF-Token` header.
- `GET /api/v1/watches/summary` serves the watchlist, sparklines included, in one request.

**Development.** The `frontend` Compose service runs the Vite dev server on port 5173 with hot reload. `node_modules` lives in an anonymous volume, so run all npm commands in Docker, never on the host.

| Command | Does |
|---------|------|
| `make fe-test` | Vitest with coverage; 80% gate |
| `make fe-lint` | ESLint, `tsc` typecheck, Prettier check |
| `make fe-types` | Export the backend OpenAPI schema to `frontend/openapi.json` and regenerate `src/api/schema.d.ts`. Run it after changing API schemas; CI fails if either file is stale |
| `make logs-fe` | Follow the dev server logs |
| `make seed-history` | Dev only: backfill 90 days of synthetic daily snapshots per product so charts have shape. It is idempotent, never touches current prices or alerts, and refuses to run when `COOKIE_SECURE=true` unless given `--force`. Example: `make seed-history ARGS="--days 30 --product-id 4"` |

After adding or upgrading an npm package, refresh the dev container's `node_modules` volume. Otherwise Vite reports `Failed to resolve import`:

```sh
docker run --rm -v "$PWD/frontend":/app -w /app node:22-alpine npm install --save-exact <pkg>
docker compose up -d --build -V --wait frontend
```

**Production image.**
- `frontend/Dockerfile` has a `prod` target. It runs a static build served by nginx 1.27, which also proxies `/api`.
- Try it locally with `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build`, then open http://localhost:8081.
- Pages are code-split per route.
- nginx sends a strict Content-Security-Policy (`script-src 'self'` plus the hash of the inline theme script in `index.html`), `X-Frame-Options: DENY`, `nosniff` and a referrer policy.
- If you edit that inline script, update the hash in both `frontend/nginx.conf` and `frontend/csp-theme-hash.txt`. `npm run check:csp` (also run in CI) prints the expected value.
- Behind HTTPS, set `COOKIE_SECURE=true` and a real `JWT_SECRET`.

## Development

Everything runs in Docker; no local Python setup is needed.

| Command | Does |
|---------|------|
| `make up` | Build and start the stack in the background |
| `make down` | Stop the stack |
| `make logs` | Follow API logs |
| `make migrate` | `alembic upgrade head` |
| `make lint` | `ruff check .` |
| `make test` | Start `db-test` (Postgres 16, tmpfs) and run pytest; coverage must be at least 85% |
| `make check-url URL=<url>` | Show how PriceWatch would handle one product URL: strategy, robots.txt decision, crawl delay, and the parsed price/stock/title or the rejection code. One page request, no database writes |
| `make openapi` | Write the API's OpenAPI schema to `frontend/openapi.json` |

Frontend commands are listed under [Frontend](#frontend).

Create a migration after changing models:

```sh
docker compose run --rm -v "$PWD":/app api alembic revision --autogenerate -m "describe change"
docker compose build api && make migrate
```

The image copies source at build time, so mount the repo (`-v "$PWD":/app`) when generating a revision so the file is written to `alembic/versions/` on the host, then rebuild before applying it.

CI (`.github/workflows/ci.yml`) runs on every push and pull request: Postgres 16 service, Python 3.12, `ruff check .` and `ruff format --check .`, `alembic upgrade head`, then `pytest` with the scheduler disabled. The 85% coverage gate is configured in `pyproject.toml`. A separate frontend job checks that the generated OpenAPI schema and TypeScript types are current, then runs lint, typecheck, Prettier, the CSP hash check, Vitest (80% gate), the production build, and a `prod` image build.

## Deployment

Production runs the static frontend on Vercel, the API plus scheduler on a single Fly.io machine, and Postgres on Neon. The browser only talks to the Vercel origin, which rewrites `/api/*` to the Fly app, so cookies stay first-party. The API must run as exactly one machine because the scheduler and the auth rate limits are in-process.

Step-by-step setup, rollback and smoke tests are in [docs/deploy.md](docs/deploy.md). Config lives in `fly.toml` and `frontend/vercel.json`.

## Known limitations and open questions

From SPEC.md section 15:

- Webhooks and email alerts are not retried, and webhook payloads are not signed.
- No snapshot retention or partitioning yet.
- USD and CAD only.
- Big retailers block bots; Amazon is unsupported without official API access, and Walmart and Target often end up `blocked`. That is the intended outcome of the polite policy.
- Some stores publish no stock data; their products have unknown stock and no restock alerts.
- JavaScript-rendered prices are unsupported.
- Website discovery: gzipped sitemaps (`.gz`) are skipped, and at most two sitemap files are read per run (one root, one index child chosen by product-likeness and the page's locale). Products found only in a sitemap get a title from the sitemap or the URL slug and are priced one product fetch at a time at the store's rate limit (5 s for a new store), so only a few get a price within the 20 s budget; the rest show "Price after adding" and are priced by the scheduler once added. Amazon and Best Buy can't be browsed; pages that render their grid with JavaScript and publish no structured data or sitemap return nothing. The result cache and rate limiter are in memory (one worker).
- Variant picker: Shopify stores only (generic stores keep the "paste the URL of a specific variant" message). Pasting a multi-price Shopify product URL in Add Product opens the picker. The variant cache (10 minutes) and rate limiter are in memory (one worker).
- Products with no watch (for example after a watch is deleted or moved to another variant) are not checked by the scheduler or manual runs; their history is kept, and a new watch makes them due again on the next tick.
- The scheduler is in-process, so multiple API replicas would run duplicate jobs.
- Set a real `JWT_SECRET` and admin password outside local dev.
