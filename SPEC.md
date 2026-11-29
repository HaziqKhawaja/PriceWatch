# PriceWatch — Technical Specification

PriceWatch is a REST API that tracks price and stock of products across retailers, scrapes them on a schedule, normalizes history with Pandas, and alerts users on price drops and restocks. This document is the v1 technical spec.

## Table of Contents

1. [Overview & Goals](#1-overview--goals)
2. [Tech Stack](#2-tech-stack)
3. [Architecture](#3-architecture)
4. [Data Model](#4-data-model)
5. [Scraping & Scheduling](#5-scraping--scheduling)
6. [Analytics (Pandas)](#6-analytics-pandas)
7. [Alerts](#7-alerts)
8. [Authentication & Authorization](#8-authentication--authorization)
9. [API Endpoints](#9-api-endpoints)
10. [Configuration](#10-configuration)
11. [Testing Strategy](#11-testing-strategy)
12. [Docker & Local Development](#12-docker--local-development)
13. [Continuous Integration](#13-continuous-integration)
14. [Milestones](#14-milestones)
15. [Future Work & Open Questions](#15-future-work--open-questions)
16. [Real Retailer Scraping (v2)](#16-real-retailer-scraping-v2)
17. [Production Deployment](#17-production-deployment)
18. [Email Alerts](#18-email-alerts)
19. [Website Product Discovery](#19-website-product-discovery)
20. [Variant Picker](#20-variant-picker)

---

## 1. Overview & Goals

**Goals**

- Expose a REST API to track price and stock for products across multiple retailers.
- Scrape tracked products on a schedule and keep a full price/stock history.
- Normalize history with Pandas (outlier removal, daily resampling, moving averages, summary stats).
- Alert users on price drops and restocks via a database notification record and an optional webhook.
- Allow users to add products by pasting a product URL.
- Export history as CSV.

**Non-goals (v1)**

- No frontend UI in this document. The web UI is specified separately in [FRONTEND_SPEC.md](FRONTEND_SPEC.md).
- No scraping of real retailers; v1 targets three bundled mock retailers. Real retailer support is specified in [section 16](#16-real-retailer-scraping-v2).
- No Celery or Redis; scheduling runs in-process.
- Each product has one currency, USD or CAD, fixed when it is added. There is no conversion and there are no exchange rates; other currencies are rejected.

## 2. Tech Stack

| Component | Choice | Purpose |
|---|---|---|
| Language | Python 3.12 | Runtime |
| Web framework | FastAPI | REST API, OpenAPI docs |
| Validation / settings | Pydantic v2 + pydantic-settings | Schemas, env-based config |
| ORM | SQLAlchemy 2.0 (sync) with psycopg 3 | Persistence |
| Migrations | Alembic | Schema versioning |
| Database | PostgreSQL 16 | Primary store (also used for tests) |
| HTTP client | Requests | Fetching retailer pages |
| HTML parsing | BeautifulSoup4 | Scraper parsers |
| Data analysis | Pandas | History normalization, stats, CSV export |
| Scheduler | APScheduler | In-process periodic scrape job |
| JWT | PyJWT | Token encode/decode (HS256) |
| Password hashing | passlib[bcrypt] | Password storage |
| Testing | PyTest, pytest-cov, httpx TestClient, `responses` | Unit/API tests, coverage gate, HTTP mocking |
| Linting | ruff | Lint (and format) |
| Containers | Docker + docker-compose | Local dev and test environment |
| CI | GitHub Actions | Lint, migrate, test on push/PR |

## 3. Architecture

### 3.1 Services and data flow

```
                         docker-compose
 ┌──────────────────────────────────────────────────────────────┐
 │                                                              │
 │  client ──HTTP /api/v1──►  api (FastAPI)                     │
 │  (curl, scripts)           │  ├─ routes ► services ► SQLAlchemy│
 │                            │  └─ APScheduler (in-process)    │
 │                            │        │                        │
 │                            │        ▼ every N minutes        │
 │                            │   scraping service              │
 │                            │     │  GET (Requests)           │
 │                            │     ▼                           │
 │                            │  mock-retailers ◄── 3 fake stores│
 │                            │     (HTML)                      │
 │                            │     │ parse via scraper registry│
 │                            │     ▼                           │
 │                            │  snapshot + product update      │
 │                            │     ▼                           │
 │                            │  alerts service ──► notifications row
 │                            │                  └─► POST webhook_url
 │                            ▼                                 │
 │                         db (Postgres 16)                     │
 │                                                              │
 │                         db-test (Postgres 16, tests only)    │
 └──────────────────────────────────────────────────────────────┘
```

| Service | Description |
|---|---|
| `api` | FastAPI app with the APScheduler instance started in the lifespan handler. |
| `db` | PostgreSQL 16, application data. |
| `db-test` | Separate PostgreSQL 16 used only by the test suite. |
| `mock-retailers` | Small static/FastAPI app serving 3 fake stores with different HTML structures. Prices and stock change over time (seeded random walk) so scraping produces real history. |

### 3.2 Scraper plugin interface

```python
# app/scrapers/base.py
@dataclass(frozen=True)
class ScrapeResult:
    price: Decimal              # quantized to 0.01
    in_stock: bool
    title: str
    external_id: str | None     # retailer SKU, stored in products.external_id
    currency: str | None = "USD"  # None = unspecified dollars (a "$" price with no currency code)

class ParseError(Exception): ...

class BaseScraper(ABC):
    key: str     # matches retailers.scraper_key
    domain: str  # hostname this scraper handles

    def matches(self, url: str) -> bool: ...  # hostname equality, port ignored

    @abstractmethod
    def parse(self, html: str) -> ScrapeResult: ...  # raises ParseError on failure

# app/scrapers/registry.py  (keyed by scraper_key)
def get_scraper_by_key(key: str) -> BaseScraper | None: ...
def get_scraper_for_url(url: str) -> BaseScraper | None: ...  # None => unsupported
```

### 3.3 Mock retailers

| Key | Domain | Markup style |
|---|---|---|
| `shopalpha` | `shopalpha.mock` | Price/stock/title in a JSON-LD `<script type="application/ld+json">` Product block |
| `betamart` | `betamart.mock` | Values in HTML data attributes (e.g. `data-price`, `data-stock`) |
| `gammagoods` | `gammagoods.mock` | Plain CSS classes (e.g. `.price`, `.stock-status`, `.product-title`) |

All three stores are served by the single `mock-retailers` container on port 8080. The three domains are compose network aliases of that service, and the app picks the store from the `Host` header. Product URLs look like `http://shopalpha.mock:8080/items/4412`. Retailer matching uses the URL hostname only, so the port is ignored.

### 3.4 Directory layout

```
PriceWatch/
├── app/
│   ├── main.py            # app factory, lifespan, router wiring
│   ├── config.py          # pydantic-settings
│   ├── db.py              # engine, session dependency
│   ├── scheduler.py       # APScheduler setup and job
│   ├── models/            # SQLAlchemy models
│   ├── schemas/           # Pydantic schemas
│   ├── api/routes/        # FastAPI routers
│   ├── services/
│   │   ├── scraping.py
│   │   ├── analytics.py
│   │   ├── alerts.py
│   │   └── auth.py
│   └── scrapers/          # base, registry, shopalpha, betamart, gammagoods
├── mock_retailers/        # fake store app
├── alembic/
├── tests/
│   ├── unit/
│   ├── api/
│   └── fixtures/html/
├── docker/entrypoint.sh   # migrate, seed, start uvicorn
├── .github/workflows/ci.yml
├── docker-compose.yml
├── Dockerfile
├── Makefile
├── pyproject.toml         # ruff, pytest, coverage config
├── requirements.txt
├── requirements-dev.txt
├── .env.example
└── SPEC.md
```

## 4. Data Model

All timestamps are `timestamptz`; all money columns are `Numeric(10,2)` in the owning product's currency (`products.currency`, `USD` or `CAD`, default `USD`, check-constrained; migration 0004). Primary keys are integer identities named `id`. Managed by Alembic.

### 4.1 `users`

| Column | Type | Constraints |
|---|---|---|
| id | integer | PK |
| email | text | NOT NULL, UNIQUE |
| hashed_password | text | NOT NULL |
| role | text | NOT NULL, CHECK in (`user`, `admin`), default `user` |
| created_at | timestamptz | NOT NULL, default now() |

### 4.2 `retailers`

| Column | Type | Constraints |
|---|---|---|
| id | integer | PK |
| name | text | NOT NULL |
| domain | text | NOT NULL, UNIQUE |
| scraper_key | text | NOT NULL (maps to `BaseScraper.key`) |
| active | boolean | NOT NULL, default true |
| rate_limit_seconds | integer | NOT NULL, default 1 |

### 4.3 `products`

Products are global and shared across users.

| Column | Type | Constraints |
|---|---|---|
| id | integer | PK |
| retailer_id | integer | NOT NULL, FK `retailers.id` |
| url | text | NOT NULL, UNIQUE |
| title | text | NOT NULL |
| external_id | text | NULL (retailer SKU) |
| current_price | Numeric(10,2) | NULL until first successful scrape |
| in_stock | boolean | NULL until first successful scrape |
| last_scraped_at | timestamptz | NULL |
| created_at | timestamptz | NOT NULL, default now() |

### 4.4 `price_snapshots`

| Column | Type | Constraints |
|---|---|---|
| id | integer | PK |
| product_id | integer | NOT NULL, FK `products.id` ON DELETE CASCADE |
| price | Numeric(10,2) | NOT NULL |
| in_stock | boolean | NOT NULL |
| scraped_at | timestamptz | NOT NULL, default now() |

Index: `ix_price_snapshots_product_id_scraped_at` on (`product_id`, `scraped_at`).

### 4.5 `watches`

| Column | Type | Constraints |
|---|---|---|
| id | integer | PK |
| user_id | integer | NOT NULL, FK `users.id` ON DELETE CASCADE |
| product_id | integer | NOT NULL, FK `products.id` ON DELETE CASCADE |
| target_price | Numeric(10,2) | NULL (no price alert if null) |
| notify_on_restock | boolean | NOT NULL, default false |
| webhook_url | text | NULL |
| active | boolean | NOT NULL, default true |
| price_alert_active | boolean | NOT NULL, default false (set when a price-drop alert fires; see section 7) |
| created_at | timestamptz | NOT NULL, default now() |

Constraint: UNIQUE (`user_id`, `product_id`).

### 4.6 `notifications`

| Column | Type | Constraints |
|---|---|---|
| id | integer | PK |
| watch_id | integer | NOT NULL, FK `watches.id` ON DELETE CASCADE |
| type | text | NOT NULL, CHECK in (`price_drop`, `restock`) |
| message | text | NOT NULL |
| price | Numeric(10,2) | NULL |
| created_at | timestamptz | NOT NULL, default now() |
| delivered | boolean | NOT NULL, default false (true only after a successful webhook POST) |
| delivery_error | text | NULL |
| read_at | timestamptz | NULL until the user marks it read |

### 4.7 `scrape_runs`

| Column | Type | Constraints |
|---|---|---|
| id | integer | PK |
| started_at | timestamptz | NOT NULL |
| finished_at | timestamptz | NULL until the run completes |
| products_attempted | integer | NOT NULL, default 0 |
| succeeded | integer | NOT NULL, default 0 |
| failed | integer | NOT NULL, default 0 |
| error_summary | text | NULL |

### 4.8 Relationships

- `retailers` 1—N `products`
- `products` 1—N `price_snapshots`
- `users` 1—N `watches` N—1 `products` (many-to-many between users and products via `watches`)
- `watches` 1—N `notifications`

## 5. Scraping & Scheduling

**Scheduler**

- An APScheduler job runs every `SCRAPE_INTERVAL_MINUTES` (default 60), started in the FastAPI lifespan, in-process.
- `SCHEDULER_ENABLED=false` disables it; tests use this.
- Admins can trigger a run immediately (see section 9).

**Per-product scrape**

1. GET the product URL with a timeout (`SCRAPER_TIMEOUT_SECONDS`) and a custom `User-Agent`.
2. On network errors or 5xx responses, retry up to 3 times (`SCRAPER_MAX_RETRIES`) with exponential backoff of 1s, 2s, 4s.
3. Parse the response with the scraper resolved from the registry.
4. Insert a `price_snapshots` row.
5. Update the product's `current_price`, `in_stock`, `last_scraped_at`.
6. Evaluate watches (section 7).

**Rate limiting**: requests to a domain are spaced by at least `retailers.rate_limit_seconds`.

**Run tracking**: each run creates a `scrape_runs` row recording attempted/succeeded/failed counts and `error_summary`. Parse failures are logged, count as failed, and do not abort the run. Inactive retailers (`active = false`) are skipped.

**Adding a product** (`POST /products` with a URL)

1. Match the URL's domain to a retailer; respond 400 if unsupported.
2. Normalize the URL (lowercase scheme and host, drop fragment and trailing slash). If a product with that URL exists, reuse it without scraping. Otherwise scrape immediately (502 on fetch/parse failure) and create the product plus its first snapshot.
3. Get or create the requesting user's watch (re-posting returns the existing watch).

## 6. Analytics (Pandas)

All logic lives in `app/services/analytics.py` as pure functions that take a DataFrame (columns `scraped_at`, `price`, `in_stock`) and return DataFrames/dicts. No DB access, so they are directly unit testable.

**Pipeline**

1. **Outlier filter** — drop rows with `price <= 0`. If there are 8 or more points, additionally drop IQR outliers: keep prices within [Q1 − 1.5·IQR, Q3 + 1.5·IQR]. With fewer than 8 points only the `<= 0` filter applies. Skipped entirely when `include_outliers=true`.
2. **Daily resample** — resample to 1 day taking the last price per day; forward-fill gaps. `in_stock` is resampled the same way (last per day) and forward-filled.
3. **Moving averages** — 7-day and 30-day rolling means over the daily series, `min_periods=1`.
4. **Stats** — computed over the window: `current`, `min`, `max`, `mean`, `pct_change` over the window (first to last daily price), `is_all_time_low` flag, and current price vs 30-day average.

**Query parameters**: `days` (window, default 90, range 1–3650), `hours` (optional, range 1–168; switches to the hourly mode below and overrides `days`), `include_outliers` (default false).

**Windowing rules**

- Moving averages are computed over the full daily history *before* the window is cut, so `ma_30` on the first window day already reflects the preceding 30 days.
- The window is the last `days` calendar days (UTC) ending today. The series never extends past the last observed day.
- `include_outliers=true` skips filtering entirely (including the `price <= 0` rule). If that makes a percentage's base 0, the percentage is `null`.

**Hourly mode** (`hours=N`, `build_hourly_trends`; used by the product page's 24H range)

- No daily resample. The series is the outlier-filtered raw snapshots with `now − N hours ≤ scraped_at ≤ now`, oldest first.
- Each point's `date` is the snapshot's full ISO timestamp (`"2026-11-27T03:15:08+00:00"`) instead of a calendar date. Snapshots that fall in the same second collapse to one point (the last).
- If a snapshot exists before the window, a **carry-in** point at the window start holds its price and stock, so the line spans the whole window.
- `ma_7` / `ma_30` are the daily moving averages for the point's UTC day. Stats are computed over the hourly points; `is_all_time_low` still uses full history.
- The response's `hours` is N and `days` is `ceil(N / 24)`. In daily mode `hours` is `null`.

**Trends output shape**

```json
{
  "product_id": 12,
  "days": 90,
  "hours": null,
  "include_outliers": false,
  "series": [
    {
      "date": "2026-11-24",
      "price": 49.99,
      "in_stock": true,
      "ma_7": 51.20,
      "ma_30": 53.10
    }
  ],
  "stats": {
    "current": 49.99,
    "min": 44.50,
    "max": 62.00,
    "mean": 53.40,
    "pct_change": -8.3,
    "is_all_time_low": false,
    "vs_30d_avg_pct": -5.9
  }
}
```

Edge cases: empty input returns `series: []` and null stats; a single point returns one series row with `pct_change: 0`.

The all-time-low flag compares the current price to the minimum across the product's full (outlier-filtered) history, not just the window. The CSV export (`?normalized=true`) uses the same normalized DataFrame via `to_csv`.

## 7. Alerts

Alerts are evaluated by the alerts service after every snapshot is written, for each active watch on that product. Rules compare the new snapshot against the **previous** snapshot (if any).

**Price drop** uses a per-watch flag, `watches.price_alert_active`:
- If `target_price` is set, the new price is `<= target_price`, and the flag is off, a notification is created and the flag is turned on.
- If the new price is `> target_price`, the flag is turned off, which re-arms the alert.
- Changing `target_price` through `PATCH /watches/{id}` also turns the flag off.

This fires once per drop below target and never repeats while the price stays there. Unlike a rule that compares each snapshot with the previous one, it also fires when a watch is created (or its target raised) while the price is already below target.

**Restock** triggers when `watch.notify_on_restock` is true and stock went from `false` (previous snapshot) to `true` (new snapshot). A first snapshot (no previous) never triggers a restock.

**On trigger**

1. Insert a `notifications` row (`type`, `message`, `price`) in the same transaction as the snapshot.
2. After that transaction commits, if `webhook_url` is set, POST a JSON payload with a 5s timeout. On success set `delivered = true`. On failure or non-2xx, store the error in `delivery_error`. No retries in v1. A webhook failure never marks the product scrape as failed.

**Example webhook payload**

```json
{
  "type": "price_drop",
  "notification_id": 481,
  "watch_id": 7,
  "product": {
    "id": 12,
    "title": "Acme Wireless Headphones",
    "url": "http://shopalpha.mock:8080/items/4412",
    "retailer": "ShopAlpha"
  },
  "price": 49.99,
  "target_price": 50.00,
  "previous_price": 54.99,
  "in_stock": true,
  "currency": "USD",  // the product's currency: "USD" or "CAD"
  "triggered_at": "2026-11-26T14:03:11Z"
}
```

For `restock`, `type` is `"restock"` and `target_price` may be null.

### Webhook URL safety (SSRF)

Webhook URLs are user-supplied and requested by the server, so they are restricted to public destinations (`app/services/url_safety.py`):

- **On write** (`POST /watches`, `PATCH /watches/{id}`), the URL must be absolute `http`/`https`, contain no credentials, and have a valid port. An IP-literal host must be public. A hostname must resolve, and every address it resolves to must be public. Violations return 422.
- **Public** means globally routable unicast (`ipaddress.is_global` and not multicast). This blocks loopback, RFC 1918 private ranges, link-local (including cloud metadata `169.254.169.254`), CGNAT `100.64.0.0/10`, unspecified, reserved, multicast, broadcast, and IPv6 ULA and link-local. IPv4-mapped, 6to4, and Teredo IPv6 addresses are judged by their embedded IPv4 address.
- **On delivery**, the URL is re-checked, so rows stored before this rule or under different DNS are blocked with `delivery_error` set to `Blocked: ...`. The HTTP transport also resolves and checks the host when it opens the socket, then connects to that exact vetted IP. This defeats DNS rebinding between the check and the request. TLS SNI and certificate verification still use the hostname.
- Redirects are not followed (a 3xx is recorded as a failed delivery), and proxy environment variables are ignored.
- `WEBHOOK_ALLOWED_HOSTS` (comma-separated hostnames, empty by default) exempts specific hosts from the address check. It is meant for local testing, e.g. `host.docker.internal`, and should stay empty in production.

## 8. Authentication & Authorization

- **Tokens**: JWT, HS256, signed with `JWT_SECRET`, expiry `JWT_EXPIRE_MINUTES` (default 60). Claims: `sub` (user id), `role`, `sat` (session start, Unix seconds), `exp`. Implemented with PyJWT.
- **Passwords**: hashed with bcrypt via passlib.
- **Login**: OAuth2 password form (`POST /auth/login`) returns `{"access_token": "...", "token_type": "bearer"}`. It also sets two cookies for browser clients: `pw_access` (the JWT; HttpOnly, SameSite=Lax, Path=/api) and `pw_csrf` (a random token, readable by JavaScript, SameSite=Lax, Path=/). Both get `Secure` when `COOKIE_SECURE=true`.
- **Two ways to authenticate**: an `Authorization: Bearer <jwt>` header (checked first), or the `pw_access` cookie.
- **CSRF**: cookie-authenticated `POST`/`PATCH`/`PUT`/`DELETE` requests must send an `X-CSRF-Token` header equal to the `pw_csrf` cookie, or they get 403. Bearer requests are exempt, and so are login and register.
- **Sliding renewal (cookie sessions only)**: when less than half of `JWT_EXPIRE_MINUTES` remains, a successful cookie request gets fresh cookies. The new token keeps the original `sat`, and `exp` never goes past `sat + SESSION_MAX_HOURS` (default 168). Bearer tokens are never renewed.
- **Logout**: `POST /auth/logout` clears both cookies (204). It needs the CSRF header when a session cookie is present.
- **Roles**: `user` and `admin`. Self-registration always creates `user`.
- **Admin-only routes**: retailer management, manually triggering a scrape run, and viewing `scrape_runs`. Non-admins receive 403; missing/invalid token receives 401.
- **Ownership**: watches and notifications are scoped to the authenticated user; accessing another user's watch returns 404.
- **Admin seeding**: on startup the first admin is created from `ADMIN_EMAIL` / `ADMIN_PASSWORD` if no user with that email exists.


## 9. API Endpoints

All routes live under `/api/v1`, except `GET /health`. Auth is a JWT, sent as a bearer token (`Authorization: Bearer <token>`) or as the `pw_access` session cookie (see section 8). Auth levels: **public** (no token), **user** (any authenticated user), **admin** (role `admin`). Products are global; watches and notifications are per-user.

### 9.1 Conventions

**Pagination.** List endpoints accept `limit` (default `50`, max `200`) and `offset` (default `0`). Responses use the envelope:

```json
{ "items": [ ... ], "total": 137, "limit": 50, "offset": 0 }
```

**Errors.** All errors return `{"detail": ...}`. For 422, `detail` is the FastAPI/Pydantic list of validation errors; otherwise it is a string.

| Status | Used for |
|--------|----------|
| 400 | Unsupported retailer (URL domain has no active retailer) |
| 401 | Missing, invalid, or expired token; bad login credentials |
| 403 | Authenticated but not permitted (non-admin on admin route); missing or invalid CSRF token on a cookie-authenticated mutation |
| 404 | Resource not found, or owned by another user (watches, notifications) |
| 409 | Conflict (duplicate email on register; duplicate watch for the same user and product) |
| 502 | Product page could not be fetched or parsed when adding a product |
| 422 | Request validation failure |

### 9.2 Health

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/health` | public | Not under `/api/v1`. Runs `SELECT 1`; returns `{"status":"ok"}` or 503 if the DB is unreachable. |

### 9.3 Auth

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/auth/register` | public | Create a `user`-role account (email, password). 409 if email exists. |
| POST | `/auth/login` | public | OAuth2 password form (`username`=email, `password`); returns `{"access_token", "token_type":"bearer"}`. |
| POST | `/auth/logout` | public | Clear the session cookies; returns 204. Requires `X-CSRF-Token` when a `pw_access` cookie is sent. |
| GET | `/auth/me` | user | Current user profile. |

### 9.4 Products

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/products` | user | Submit a product URL. Matches retailer (400 if unsupported), scrapes immediately, creates the product or reuses the existing one, and creates a watch for the caller. |
| GET | `/products` | user | Paginated list. Filters: `retailer` (name or id), `in_stock` (bool). |
| GET | `/products/{id}` | user | Product detail with current price and stock. |

### 9.5 History & Trends

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/products/{id}/history` | user | Raw `price_snapshots`, paginated, newest first. |
| GET | `/products/{id}/trends` | user | Normalized series plus stats. Query: `days` (default 90), `hours` (1–168, raw snapshots instead of daily points), `include_outliers` (default `false`). |
| GET | `/products/{id}/history.csv` | user | CSV export (Pandas `to_csv`). `?normalized=true` for the normalized series; default is raw. Also accepts `days` and `include_outliers` when normalized. |

### 9.6 Watches

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/watches` | user | Current user's watches (paginated). |
| GET | `/watches/summary` | user | Watches plus retailer, `last_scraped_at`, and a `trend` sparkline (`days` 1–90, default 30): daily normalized points, `pct_change` (null when fewer than 2 points), `is_all_time_low`. Paginated; a constant number of queries no matter how many watches there are. |
| POST | `/watches` | user | Watch an existing product (`product_id`, optional `target_price`, `notify_on_restock`, `webhook_url`). 404 unknown product; 409 duplicate. |
| PATCH | `/watches/{id}` | user | Update fields or toggle `active`. Owner only (404 otherwise). |
| DELETE | `/watches/{id}` | user | Delete a watch. Owner only (404 otherwise). Returns 204. |

### 9.7 Notifications

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/notifications` | user | Current user's notifications, newest first, paginated. `?unread=true` filters to `read_at IS NULL`. |
| POST | `/notifications/{id}/read` | user | Mark a notification read (sets `read_at`; idempotent). Owner only (404 otherwise). |

### 9.8 Admin

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/admin/retailers` | admin | List retailers. |
| POST | `/admin/retailers` | admin | Create a retailer (`name`, `domain`, `scraper_key`, `rate_limit_seconds`). 409 on duplicate domain. |
| PATCH | `/admin/retailers/{id}` | admin | Update `active`, `rate_limit_seconds`, etc. |
| POST | `/admin/scrape-runs` | admin | Trigger a scrape run now; returns 202 with the new run record. |
| GET | `/admin/scrape-runs` | admin | List past runs (paginated, newest first). |

### 9.9 Examples

**`POST /api/v1/products`**

Request:

```json
{ "url": "http://shopalpha.mock:8080/items/4412" }
```

Response `201 Created` (`200 OK` if the product already existed; a watch is created either way):

```json
{
  "id": 17,
  "retailer": { "id": 1, "name": "ShopAlpha", "domain": "shopalpha.mock" },
  "url": "http://shopalpha.mock:8080/items/4412",
  "title": "Acme Noise-Cancelling Headphones",
  "external_id": "4412",
  "current_price": "129.99",
  "in_stock": true,
  "last_scraped_at": "2026-11-15T10:02:11Z",
  "created_at": "2026-11-15T10:02:11Z",
  "watch": { "id": 52, "target_price": null, "notify_on_restock": false, "active": true }
}
```

Unsupported domain:

```json
{ "detail": "Unsupported retailer: example.com" }
```

**`GET /api/v1/products/17/trends?days=7`**

```json
{
  "product_id": 17,
  "days": 7,
  "hours": null,
  "include_outliers": false,
  "series": [
    { "date": "2026-11-09", "price": 139.99, "ma_7": 139.99, "ma_30": 139.99, "in_stock": true },
    { "date": "2026-11-10", "price": 134.99, "ma_7": 137.49, "ma_30": 137.49, "in_stock": true },
    { "date": "2026-11-11", "price": 134.99, "ma_7": 136.66, "ma_30": 136.66, "in_stock": false },
    { "date": "2026-11-12", "price": 134.99, "ma_7": 136.24, "ma_30": 136.24, "in_stock": true },
    { "date": "2026-11-13", "price": 129.99, "ma_7": 134.99, "ma_30": 134.99, "in_stock": true }
  ],
  "stats": {
    "current": 129.99,
    "min": 129.99,
    "max": 139.99,
    "mean": 134.99,
    "pct_change": -7.14,
    "is_all_time_low": true,
    "vs_30d_avg_pct": -3.70
  }
}
```

Empty or single-point history returns `series` with 0 or 1 entries and stats computed over what exists (`pct_change` is `0.0` for a single point; all stats are `null` when empty).

**`POST /api/v1/watches`**

Request:

```json
{
  "product_id": 17,
  "target_price": 119.99,
  "notify_on_restock": true,
  "webhook_url": "https://hooks.example.com/pricewatch"
}
```

Response `201 Created`:

```json
{
  "id": 53,
  "product_id": 17,
  "target_price": "119.99",
  "notify_on_restock": true,
  "webhook_url": "https://hooks.example.com/pricewatch",
  "active": true,
  "created_at": "2026-11-15T10:05:40Z"
}
```

**`GET /api/v1/products/17/history.csv`** (raw, default)

```csv
scraped_at,price,in_stock
2026-11-13T08:00:03+00:00,134.99,True
2026-11-13T09:00:02+00:00,129.99,True
2026-11-13T10:00:04+00:00,129.99,False
```

With `?normalized=true` the columns are `date,price,ma_7,ma_30,in_stock`. Responses use `Content-Type: text/csv` and `Content-Disposition: attachment; filename="product-17-history.csv"`.

---

## 10. Configuration

Settings are loaded by `pydantic-settings` from environment variables (and `.env` in local dev). A `.env.example` is committed with the defaults below.

| Name | Default | Description |
|------|---------|-------------|
| `DATABASE_URL` | `postgresql+psycopg://pricewatch:pricewatch@db:5432/pricewatch` | SQLAlchemy URL for the main database. |
| `TEST_DATABASE_URL` | `postgresql+psycopg://pricewatch:pricewatch@db-test:5432/pricewatch_test` | Database used by the test suite. |
| `JWT_SECRET` | none (required; `.env.example` uses a placeholder) | HS256 signing key. Must be overridden outside local dev. |
| `JWT_EXPIRE_MINUTES` | `60` | Access token lifetime. For cookie sessions it is the idle timeout, because active sessions renew themselves. |
| `SESSION_MAX_HOURS` | `168` | Absolute cap on a cookie session's lifetime; renewal stops after this. |
| `COOKIE_SECURE` | `false` | Adds the `Secure` flag to the session cookies. Must be `true` in production (HTTPS). |
| `SCRAPE_INTERVAL_MINUTES` | `60` | Interval of the APScheduler scrape job. |
| `SCHEDULER_ENABLED` | `true` | Set to `false` to skip starting the scheduler (used by tests). |
| `SCRAPER_TIMEOUT_SECONDS` | `10` | Per-request HTTP timeout for scraping. |
| `SCRAPER_MAX_RETRIES` | `3` | Retries on network errors or 5xx, with 1s/2s/4s backoff. |
| `ADMIN_EMAIL` | none | Email of the seeded first admin (seeding is skipped if unset). |
| `ADMIN_PASSWORD` | none | Password of the seeded first admin. |
| `LOG_LEVEL` | `INFO` | Python logging level. |
| `WEBHOOK_ALLOWED_HOSTS` | empty | Comma-separated hostnames exempt from the webhook private-address block (local testing only; see section 7). |

When running on the host (outside compose), hostnames `db` and `db-test` become `localhost` with the mapped ports from section 12.

---

## 11. Testing Strategy

Tests run against real PostgreSQL (the `db-test` service), not SQLite, so behavior such as `Numeric(10,2)`, `timestamptz`, and unique constraints matches production.

### 11.1 Fixtures (`tests/conftest.py`)

| Fixture | Scope | Behavior |
|---------|-------|----------|
| `engine` | session | Creates an engine from `TEST_DATABASE_URL` and runs `alembic upgrade head` once, so migrations are exercised too. |
| `db_session` | function | Opens a connection, begins an outer transaction, binds a `Session` with `join_transaction_mode="create_savepoint"`, yields it, then rolls back. No data leaks between tests. |
| `client` | function | `fastapi.testclient.TestClient(app)` with `app.dependency_overrides[get_db]` returning `db_session`. `SCHEDULER_ENABLED=false` is set before the app is imported. |
| `user_token` / `admin_token` | function | Create a `user` and an `admin` row via the service layer and return a signed JWT for each. |
| `auth_headers` / `admin_headers` | function | `{"Authorization": f"Bearer {token}"}` helpers built on the token fixtures. |
| `mock_http` | function | `responses.RequestsMock` activated for the test; outbound HTTP to retailers is served from `tests/fixtures/html/` or failure responses. Any unmatched request fails the test. |
| `seed_retailers` | function | Inserts the three mock retailers (`shopalpha`, `betamart`, `gammagoods`). |

### 11.2 Layout

```
tests/
├── conftest.py
├── fixtures/
│   └── html/
│       ├── shopalpha_in_stock.html      # JSON-LD
│       ├── shopalpha_out_of_stock.html
│       ├── betamart_product.html        # data attributes
│       ├── gammagoods_product.html      # plain CSS classes
│       └── malformed.html
├── unit/
│   ├── test_scrapers.py          # parsers vs. saved HTML
│   ├── test_scraper_registry.py
│   ├── test_scraping_retry.py    # backoff via `responses`
│   ├── test_analytics.py         # synthetic DataFrames
│   ├── test_alerts.py            # edge-trigger logic
│   └── test_security.py          # JWT + password helpers
└── api/
    ├── test_auth.py
    ├── test_products.py          # add product (scraping mocked)
    ├── test_history_trends.py    # trends + CSV
    ├── test_watches.py           # CRUD + ownership (404 for others)
    ├── test_notifications.py
    ├── test_admin.py             # 403 for non-admin
    └── test_health.py
```

### 11.3 What is covered

- **Unit:** each scraper's parser; analytics functions with gaps, outliers (including the under-8-points no-filter case), a single point, and empty input; alert edge-trigger and restock logic; retry/backoff timing (sleep patched) on network errors and 5xx; JWT and password helpers.
- **API:** register/login/me flow; product add with scraping mocked (201, reuse, 400 unsupported); watch CRUD with ownership checks; trends and CSV responses; admin role enforcement; 409 and 422 error paths.

### 11.4 Coverage gate

```toml
# pyproject.toml
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "--cov=app --cov-report=term-missing --cov-fail-under=85"

[tool.coverage.run]
branch = true
omit = ["alembic/*", "mock_retailers/*"]
```

The test run fails if total coverage drops below 85%.

---

## 12. Docker & Local Development

### 12.1 Dockerfile

Multi-stage build:

1. **`builder`** (`python:3.12-slim`): installs build deps, creates a virtualenv at `/opt/venv`, and installs `requirements.txt` (including dev/test deps in a `dev` build target).
2. **`runtime`** (`python:3.12-slim`): copies `/opt/venv` and the app source, creates a non-root user `app` (`USER app`), sets `PYTHONUNBUFFERED=1`, exposes 8000, and runs `./docker/entrypoint.sh`.

The entrypoint runs `alembic upgrade head`, seeds retailers and the admin user (idempotent), then `exec uvicorn app.main:app --host 0.0.0.0 --port 8000`.

### 12.2 docker-compose.yml outline

```yaml
services:
  api:
    build: .
    ports: ["8000:8000"]
    env_file: .env
    depends_on:
      db:
        condition: service_healthy
      mock-retailers:
        condition: service_healthy
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request as u; u.urlopen('http://localhost:8000/health')"]
      interval: 10s
      retries: 5

  db:
    image: postgres:16
    environment: { POSTGRES_USER: pricewatch, POSTGRES_PASSWORD: pricewatch, POSTGRES_DB: pricewatch }
    ports: ["5432:5432"]
    volumes: ["pgdata:/var/lib/postgresql/data"]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U pricewatch -d pricewatch"]
      interval: 5s
      retries: 10

  db-test:
    image: postgres:16
    environment: { POSTGRES_USER: pricewatch, POSTGRES_PASSWORD: pricewatch, POSTGRES_DB: pricewatch_test }
    ports: ["5433:5432"]
    tmpfs: ["/var/lib/postgresql/data"]   # ephemeral, fast
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U pricewatch -d pricewatch_test"]
      interval: 5s
      retries: 10

  mock-retailers:
    build: { context: ., dockerfile: mock_retailers/Dockerfile }
    ports: ["8080:8080"]
    networks:
      default:
        aliases: [shopalpha.mock, betamart.mock, gammagoods.mock]
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request as u; u.urlopen('http://localhost:8080/health')"]
      interval: 5s
      retries: 10

volumes:
  pgdata:
```

`db-test` is not a dependency of `api`; it is started on demand by the test target (`depends_on` on a `test` profile or `make test`).

### 12.3 Startup sequence

1. `db` and `mock-retailers` become healthy.
2. `api` container starts and the entrypoint runs `alembic upgrade head`.
3. Seed step upserts the retailers (`shopalpha`, `betamart`, `gammagoods`) and creates the admin from `ADMIN_EMAIL`/`ADMIN_PASSWORD` if absent.
4. Uvicorn starts; the FastAPI lifespan starts APScheduler (unless `SCHEDULER_ENABLED=false`).
5. `/health` returns 200; Swagger UI is at `http://localhost:8000/docs`.

Run tests with `docker compose run --rm api pytest` (with `db-test` up).

### 12.4 Makefile targets

| Target | Command |
|--------|---------|
| `up` | `docker compose up --build -d` |
| `down` | `docker compose down` |
| `test` | `docker compose up -d db-test && docker compose run --rm api pytest` |
| `lint` | `docker compose run --rm --no-deps api sh -c "ruff check . && ruff format --check ."` |
| `migrate` | `docker compose run --rm api alembic upgrade head` |
| `openapi` | Export `app.openapi()` to `frontend/openapi.json` (no server or database needed; used for frontend type generation) |

---

## 13. Continuous Integration

GitHub Actions runs on every push and pull request. Postgres 16 runs as a service container, so `docker compose` is not needed in CI.

```yaml
# .github/workflows/ci.yml
name: CI

on:
  push:
  pull_request:

jobs:
  test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env:
          POSTGRES_USER: pricewatch
          POSTGRES_PASSWORD: pricewatch
          POSTGRES_DB: pricewatch_test
        ports:
          - 5432:5432
        options: >-
          --health-cmd "pg_isready -U pricewatch -d pricewatch_test"
          --health-interval 5s
          --health-timeout 5s
          --health-retries 10
    env:
      DATABASE_URL: postgresql+psycopg://pricewatch:pricewatch@localhost:5432/pricewatch_test
      TEST_DATABASE_URL: postgresql+psycopg://pricewatch:pricewatch@localhost:5432/pricewatch_test
      JWT_SECRET: ci-only-secret
      SCHEDULER_ENABLED: "false"
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: pip
      - name: Install dependencies
        run: pip install -r requirements.txt -r requirements-dev.txt
      - name: Lint
        run: |
          ruff check .
          ruff format --check .
      - name: Apply migrations
        run: alembic upgrade head
      - name: Test
        run: pytest   # coverage flags and the 85% gate come from pyproject addopts
```

---

## 14. Milestones

1. **Scaffold, Docker, DB models, Alembic.**
   - `docker compose up` starts `db`, `mock-retailers` (placeholder), and `api` (`db-test` is started by `make test`); `GET /health` returns 200.
   - All tables in section 4 exist via a single Alembic migration; `alembic upgrade head` and `downgrade base` both succeed on a clean DB.
   - `make up|down|lint|migrate` work; `ruff check` passes.

2. **Auth (JWT, roles).**
   - Register, login, and `/auth/me` work; duplicate email returns 409; bad credentials return 401.
   - Expired or tampered tokens return 401; a non-admin hitting an admin route returns 403.
   - Admin is seeded from `ADMIN_EMAIL`/`ADMIN_PASSWORD` on startup, idempotently.

3. **Mock retailers, scrapers, product add.**
   - The mock service serves 3 stores with distinct markup (JSON-LD, data attributes, CSS classes) and time-varying price and stock.
   - Each scraper's parser passes against its saved HTML fixtures; the registry resolves a URL to the right scraper.
   - `POST /products` returns 201 with a scraped product and a watch, reuses an existing product, and returns 400 for an unsupported domain.

4. **Scheduler, retries, scrape_runs.**
   - The scheduler runs every `SCRAPE_INTERVAL_MINUTES`, writes a `price_snapshots` row and updates product fields per product, and is disabled by `SCHEDULER_ENABLED=false`.
   - Retries follow 1s/2s/4s on network errors and 5xx; parse failures are logged and do not abort the run; per-domain rate limiting is honored.
   - Each run creates a `scrape_runs` row with correct attempted/succeeded/failed counts; `POST /admin/scrape-runs` triggers a run and `GET` lists them.

5. **Analytics, trends, CSV.**
   - `services/analytics.py` implements outlier filter, daily resample with forward-fill, 7/30-day MAs, and stats, with unit tests for gaps, outliers, single-point, and empty input.
   - `GET /products/{id}/trends` returns the documented shape and respects `days`, `hours` and `include_outliers`.
   - `history.csv` returns raw or normalized data with correct headers and content type.

6. **Watches, alerts, webhooks.**
   - Watch CRUD works with owner-only enforcement (404 for others, 409 for duplicates).
   - Price-drop alerts fire once per drop to or below `target_price` (no repeat while the price stays below; re-armed when it rises above or the target changes); restock alerts fire only on false to true.
   - Each alert writes a `notifications` row; webhook delivery POSTs JSON with a 5s timeout and records failures in `delivery_error`; `GET /notifications` supports `?unread`.

7. **Test hardening and CI.**
   - Total coverage is at least 85% and enforced by `--cov-fail-under=85`.
   - The GitHub Actions workflow in section 13 passes on a clean push: ruff, migrations, and pytest.
   - `docker compose run --rm api pytest` passes locally; `.env.example` lists every variable in section 10.

---

## 15. Future Work & Open Questions

Out of scope for v1 (see non-goals), candidates for later:

- **Real retailer adapters:** now specified in [section 16](#16-real-retailer-scraping-v2). Proxy and anti-bot evasion stay out of scope permanently.
- **Multi-currency:** add a currency column to snapshots and conversion rates. Currency is per product (USD or CAD) with no conversion.
- **Email alerts:** now specified in [section 18](#18-email-alerts).
- **Frontend dashboard:** charts over `/trends`; v1 is API only.
- **Per-product scrape intervals:** replace the single global interval with adaptive or per-product scheduling.
- **Celery (or similar) workers:** only if scale outgrows the in-process APScheduler; note that multiple API replicas would run duplicate jobs, which needs a single scheduler instance or a lock.

Open questions:

- Webhook retry policy (v1 records failure and does not retry).
- Snapshot retention and partitioning once `price_snapshots` grows large.
- Whether webhook payloads should be signed (HMAC) for receivers.

---

## 16. Real Retailer Scraping (v2)

This section extends v1 so users can track products on real stores. It is a plan: sections 3–14 describe the system as built, and are updated to match this section as each milestone (S1, S2) lands. Where this section conflicts with earlier sections, this section wins.

### 16.1 Goals and principles

PriceWatch is a personal / portfolio tool: a few dozen products, checked every 6 hours. The scraper is **polite by design** and accepts that some sites will refuse it.

- **Only fetch what a user asked for.** PriceWatch fetches product URLs that users added, plus each site's `robots.txt`. It never crawls, follows links, or discovers products.
- **Obey robots.txt strictly.** There is no override. A disallowed URL is rejected when it is added and skipped at scrape time.
- **Identify honestly.** PriceWatch sends a stable, descriptive `User-Agent` with a link to a page explaining the bot (16.6). It never sends a browser user agent or fakes fingerprints.
- **Back off, don't evade.** A 429 response slows PriceWatch down; a 403 or CAPTCHA page stops it. No proxies, no headless browser, no CAPTCHA solving. These are permanent non-goals, not deferred work.
- **Prefer official APIs** where a retailer offers one (Best Buy now; Amazon if access is ever obtained).
- **Never guess a price.** If a page can't be read confidently, the URL is rejected with a specific reason instead of saving a possibly wrong number.
- **USD or CAD** per product, no conversion. Offers in any other currency are rejected. A "$" price with no currency code is unspecified dollars: new products resolve it by domain (host ending in `.ca` is CAD, else USD); re-scrapes keep the stored currency. A re-scrape that returns a different explicit currency fails with `currency_changed` (no snapshot is written).

### 16.2 Retailer support

When a URL is added, the first matching strategy below handles it. Domain matching uses the hostname with any leading `www.` stripped, and also matches subdomains (`www.bestbuy.com` and `bestbuy.com` both match `bestbuy.com`).

| # | Strategy | `scraper_key` | Domains | Notes |
|---|---|---|---|---|
| 1 | Mock retailers | `shopalpha`, `betamart`, `gammagoods` | `*.mock` | Unchanged; for development and tests only. |
| 2 | Best Buy API | `bestbuy` | `bestbuy.com` | Products API, keyed by the SKU in the URL (`/site/.../<sku>.p`). Enabled only when `BESTBUY_API_KEY` is set; otherwise rejected with `api_key_required`. |
| 3 | Amazon | `amazon` | `amazon.com` | Recognized but **always rejected** with `api_key_required`. An adapter for Amazon's official product API will be built only if access is obtained (16.10). Amazon pages are never scraped directly. |
| 4 | Walmart / Target | `walmart`, `target` | `walmart.com`, `target.com` | HTML scrapers: JSON-LD first, then the page's embedded JSON (e.g. Walmart's `__NEXT_DATA__`). Exact paths come from pages captured during S2. **Best-effort; expect frequent `blocked` status.** |
| 5 | Shopify | `shopify` | any | Detected automatically (16.4.2). |
| 6 | Generic structured data | `generic` | any | Any page with a single schema.org `Product` offer in JSON-LD or microdata (16.4.1). |
| — | Anything else | — | — | Rejected with a reason code (16.7). |

Retailers for strategies 2–4 are seeded. For strategies 5–6, a `retailers` row is created automatically the first time a domain is added (`name` = the domain, `rate_limit_seconds` = 5).

### 16.3 Fetching rules

All HTML and robots.txt requests go through one fetch function, `app/services/fetcher.py`. Best Buy API calls go to `api.bestbuy.com`. They skip the robots.txt check, because the API's terms govern them, but follow every other rule.

**Request identity**

- `User-Agent: PriceWatch/1.0 (+https://github.com/HaziqKhawaja/PriceWatch/blob/main/docs/bot.md)`, configurable via `SCRAPER_USER_AGENT`.
- The robots.txt product token is `PriceWatch`.
- `Accept: text/html,application/xhtml+xml,application/json;q=0.9`, `Accept-Language: en-US`. No cookies are kept between requests.

**SSRF protection.** Product URLs are user input fetched by the server, so every request, including each redirect hop, goes through the same check as webhooks (`app/services/url_safety.py`):

- `http`/`https` only
- no embedded credentials
- every resolved IP must be public

Hosts in `SCRAPER_ALLOWED_HOSTS` are exempt. Compose sets it to the three `.mock` aliases.

**Redirects** are followed manually, up to 5 hops. Every hop is re-checked for SSRF and robots.txt. A redirect to a different registrable domain is rejected (`offsite_redirect`).

**Limits**

- Timeout: `SCRAPER_TIMEOUT_SECONDS`.
- Response bodies over `SCRAPER_MAX_BYTES` (default 5 MiB) are aborted.
- HTML strategies require an HTML `Content-Type`.

**Rate limiting**

- Requests to one retailer are spaced by at least `max(retailers.rate_limit_seconds, robots Crawl-delay)`.
- Seeded real retailers use 5s; mocks keep 1s.
- At most one request to a given domain is in flight at a time.

**Response handling**

| Response | Outcome |
|---|---|
| 2xx with HTML/JSON | Parse. |
| Network error, timeout, 500/502/504 | Retry with 1s/2s/4s backoff (unchanged). After the last retry, the result is `fetch_failed`. |
| 429, or 503 with `Retry-After` | Wait `Retry-After` (capped at 1 hour) if this is an interactive add, or reschedule the product for after `Retry-After`. No immediate retry. Repeated 429s on the same retailer double its effective delay for the rest of the run. |
| 401, 403, or a challenge page (16.3.1) | `blocked`. No retry. |
| 404, 410 | `fetch_failed` with reason `not_found`. |
| Other 4xx | `fetch_failed`. |

#### 16.3.1 Block detection

A response counts as **blocked** if any of these is true:

- the status is 401 or 403
- a `cf-mitigated: challenge` header is present
- the status is 503 and the body contains a known challenge marker
- the response is 200 but the body matches a known CAPTCHA or bot-wall signature (a small list in `app/scrapers/blockwall.py`, e.g. Amazon "Robot Check", PerimeterX `px-captcha`, Cloudflare `cf-chl-`, Akamai "Access Denied")

Signatures are split into strong and weak. Strong ones (e.g. PerimeterX `px-captcha`, Cloudflare `cf-chl-`, Amazon's bot-support email, Akamai "Access Denied" + "Reference #") always count. Weak ones (`g-recaptcha`, `h-captcha`, Cloudflare's `challenge-platform` script, the phrase "robot check") also appear on real product pages, in review and newsletter forms, so they count only on pages under 150 KB that contain no schema.org `Product`/`ProductGroup` data. Real challenge pages are small; real product pages are often over 1 MB.

A blocked response puts the **whole retailer** in cooldown:

- `retailers.blocked_until = now + BLOCK_COOLDOWN_DAYS` (default 7) and `block_reason` is set.
- The scheduler skips all of that retailer's products until then.
- After the cooldown, the next due product is tried once. If it is blocked again, the cooldown restarts.
- Admins can clear a cooldown early (16.8).

#### 16.3.2 robots.txt

- Parsed with **Protego** (supports wildcards, `Allow`/`Disallow` precedence per RFC 9309, and `Crawl-delay`). `urllib.robotparser` is not used; it doesn't handle wildcards.
- Fetched from `<scheme>://<host>/robots.txt` and cached in memory per host for `ROBOTS_CACHE_HOURS` (default 24). Bodies over 500 KiB are truncated, as RFC 9309 allows.
- Unavailable robots.txt, per RFC 9309:

  | robots.txt response | Treated as |
  |---|---|
  | 2xx | Parsed and obeyed |
  | 4xx other than 429 | No restrictions (allow all) |
  | 429, 5xx, or network error | Disallow all for this host, cached for 1 hour, then refetched |

- Rules are matched against the `PriceWatch` token first, then `*`.
- Checked when a URL is added (rejected with `disallowed_by_robots`) and before every scheduled fetch. If a site later disallows a tracked product, the product's status becomes `disallowed` and it is skipped. It resumes automatically if the rules later allow it again.

### 16.4 Parsing

Both structured-data parsers live in `app/scrapers/structured_data.py`. The existing ShopAlpha JSON-LD logic moves there and is reused.

#### 16.4.1 Generic structured data

1. Collect `Product` nodes from JSON-LD (including `@graph` and arrays) and from microdata (`itemtype` ending in `schema.org/Product`).
2. Exactly one product node is required; otherwise the result is `no_product_data` (none) or `ambiguous_price` (several with different prices).
3. Offers:
   - A single `Offer` is used as-is.
   - A list of offers that all have the same price and currency is treated as one offer.
   - Several offers with different prices fail with `variant_required`.
   - An `AggregateOffer` (a low/high price range) fails with `ambiguous_price`.
4. `priceCurrency` must be `USD` or `CAD`; a missing currency is accepted as unspecified dollars (`currency=None`) only when the price text contains `$`. Anything else fails with `unsupported_currency`.
5. Availability is read from `availability`: `InStock`, `LimitedAvailability` and `OnlineOnly` mean in stock; any other value means out of stock. **A missing availability is not an error:** the price is recorded with `in_stock = null` (stock unknown), and the UI tells the user that the store doesn't publish stock data. The reverse case is rejected: if a page has availability but no usable price, the result is `no_price` (add) or `parse_failed` (scheduled scrape). The same rule applies to every strategy: price is required, stock is optional.
6. Title comes from `name`, and `external_id` from `sku`, then `gtin*`, then `productID`.

No regex or price-text heuristics are used outside structured data.

#### 16.4.2 Shopify

- **Detection on add:** fetch the product page (it's needed for the robots.txt check anyway). The store is treated as Shopify if any of these is present:
  - a `powered-by: Shopify` or `x-shopid` response header
  - `cdn.shopify.com` assets in the page
  - a `/products/<handle>` path
- **Data:** `GET <origin>/products/<handle>.js`. The robots.txt check applies to this URL as well. Prices are in cents. Stores serve it as `text/javascript`, so JSON fetches accept JavaScript content types too.
- **Variant:**
  - If the URL has `?variant=<id>`, that variant is tracked.
  - Otherwise, if the product has one variant, or all its variants have the same price, that price is tracked; in stock means any variant is available.
  - Otherwise the URL is rejected with `variant_required` ("select a size/colour on the store page and paste that URL").
- **Currency:** checked once at add time from the product page's JSON-LD `priceCurrency` or `og:price:currency` meta tag. Anything other than USD or CAD fails with `unsupported_currency`; the page currency is passed through to the result (the `.js` endpoint has none).
- **Scheduled scrapes** use only the `.js` endpoint.

#### 16.4.3 Best Buy

- `GET https://api.bestbuy.com/v1/products/<sku>.json?apiKey=…&show=sku,name,salePrice,onlineAvailability`
- Mapping: `salePrice` → price, `onlineAvailability` → in stock, `name` → title, `sku` → external_id.
- The API key is never logged, and is stripped from errors and from `scrape_error`.
- Before going live, confirm that the API terms allow keeping price history, and whether a "data from Best Buy" credit is required in the UI.

### 16.5 Scheduling

- The scheduler ticks every `SCHEDULER_TICK_MINUTES` (default 15) and scrapes products whose `next_scrape_at <= now`.
- After each attempt, `next_scrape_at = now + SCRAPE_INTERVAL_MINUTES ± SCRAPE_JITTER_PERCENT`. The interval default changes from 60 to **360** minutes and the jitter is ±10%, so requests spread out instead of all firing on the hour.
- After a failure (`fetch_failed` or `parse_failed`), the interval doubles for each consecutive failure, capped at 7 days. A success resets it.
- Products are skipped, and counted as `skipped` in the run, if their retailer is in cooldown, the retailer is inactive, or robots.txt disallows them.
- A tick with no due product (on an active retailer that isn't in cooldown) creates no `scrape_runs` row.
- A manual admin run (`POST /admin/scrape-runs`) scrapes every product, due or not, but still respects cooldowns, robots.txt and rate limits.
- Products are never deleted automatically.

### 16.6 Bot information page (`docs/bot.md`)

This page is the target of the User-Agent link. It is written in plain language for site administrators and contains:

1. **What PriceWatch is:** a self-hosted personal price tracker. It fetches only individual product pages that its user added, about every 6 hours each.
2. **What it does:** obeys robots.txt (product token `PriceWatch`, then `*`) and `Crawl-delay`; sends at most one request at a time per site, at least 5s apart; backs off on 429 and stops on 403 or CAPTCHA pages; never crawls or follows links; never runs JavaScript, uses proxies, or solves CAPTCHAs.
3. **How to opt out:**
   ```
   User-agent: PriceWatch
   Disallow: /
   ```
   PriceWatch picks up the change within 24 hours. A 403 response also stops it immediately.
4. **Contact:** GitHub issues at `https://github.com/HaziqKhawaja/PriceWatch/issues`.

The README gains a short "Responsible scraping" section that summarizes 16.1 and links to `docs/bot.md`.

### 16.7 Add-product errors

Before matching, the URL is normalized as in section 5 and the tracking parameters `utm_*`, `fbclid`, `gclid`, `ref`, `ref_` and `tag` are dropped (other parameters, such as Shopify's `variant`, are kept), so the same product pasted from different links is deduplicated. A `not_found` or `rate_limited` fetch is reported to the user as `fetch_failed`.

`POST /products` failures keep their status codes (400 for problems the user can act on, 502 for upstream failures). For these errors `detail` becomes an object instead of a string. This is an intentional exception to the convention in 9.1.

```json
{ "detail": { "code": "variant_required", "message": "This product has several variants with different prices. Pick one on the store page and paste that URL." } }
```

| Code | Status | Meaning |
|---|---|---|
| `invalid_url` | 400 | Not an http(s) URL, or credentials embedded in it. |
| `unsafe_url` | 400 | Resolves to a private or internal address. |
| `api_key_required` | 400 | Best Buy without `BESTBUY_API_KEY`, or Amazon. |
| `disallowed_by_robots` | 400 | The site's robots.txt disallows PriceWatch for this URL. |
| `no_product_data` | 400 | The page has no schema.org Product data. This replaces v1's "unsupported retailer", because any domain is now tried. |
| `ambiguous_price` | 400 | Several products or a price range on the page. |
| `variant_required` | 400 | Several variants with different prices and none selected. |
| `unsupported_currency` | 400 | The price is not in USD or CAD. |
| `currency_changed` | n/a | Re-scrape only: the store now reports a different currency than the product's (product becomes `parse_failed`). |
| `no_price` | 400 | Product data (and possibly stock status) was found, but no usable price. |
| `offsite_redirect` | 400 | The URL redirects to a different site. |
| `unsupported_retailer` | 400 | The store exists in PriceWatch but an admin has disabled it. |
| `blocked` | 502 | The site refused PriceWatch (403 or CAPTCHA), or the retailer is in cooldown. |
| `fetch_failed` | 502 | Network error, timeout, 5xx after retries, or 404. |

The same codes (minus the URL-validation ones) are stored in `products.scrape_error_code` when a scheduled scrape fails.

### 16.8 Data model and API changes

New Alembic migration:

| Table | Column | Type | Notes |
|---|---|---|---|
| `retailers` | `blocked_until` | timestamptz NULL | Cooldown end (16.3.1). |
| `retailers` | `block_reason` | text NULL | |
| `products` | `scrape_status` | text NOT NULL default `ok` | CHECK in (`ok`, `blocked`, `disallowed`, `fetch_failed`, `parse_failed`). |
| `products` | `scrape_error_code` | text NULL | A code from 16.7. |
| `products` | `scrape_error` | text NULL | Human-readable detail. |
| `products` | `consecutive_failures` | integer NOT NULL default 0 | Drives the backoff in 16.5. |
| `products` | `next_scrape_at` | timestamptz NULL | Backfilled to `now()` for existing rows. |
| `scrape_runs` | `skipped` | integer NOT NULL default 0 | |
| `price_snapshots` | `in_stock` | boolean, now NULL-able | `null` = the store doesn't publish stock. |

**Unknown stock (`in_stock = null`).** `ScrapeResult.in_stock` becomes `bool | None`. Restock alerts treat `null` as "no information": they compare the new value with the last *known* (non-null) stock value, so they fire on `false` → `true` even with `null` scrapes in between, and never on a change to or from `null`. Analytics forward-fills `in_stock` over known values only and returns `null` where stock was never known. CSV writes an empty cell. The frontend shows a "Stock unknown" badge with the tooltip "This store doesn't publish stock data".

`retailers.domain` is stored without `www.`. `scraper_key` gains the values listed in 16.2.

API:

- `GET /products` and `GET /products/{id}` return `scrape_status`, `scrape_error_code`, `scrape_error`, `next_scrape_at`.
- `GET /admin/retailers` lists retailers with cooldown state. `POST /admin/retailers/{id}/unblock` clears `blocked_until` (admin only).
- `POST /admin/scrape-runs` (manual run) scrapes all products and respects cooldowns and robots.txt like the scheduler does.
- `ScrapeRunRead` gains `skipped`.

Frontend:

- The product page and watchlist rows show a status badge for anything other than `ok` ("Blocked by site", "Disallowed by robots.txt", "Failed: …"), with the `scrape_error` text in a tooltip.
- The add-product dialog shows `detail.message`. When a product is added with unknown stock, the dialog notes "Price tracked; this store doesn't publish stock data, so restock alerts are unavailable", and the watch editor disables the restock toggle with the same explanation.

### 16.9 Configuration additions

| Name | Default | Description |
|---|---|---|
| `SCRAPER_USER_AGENT` | `PriceWatch/1.0 (+https://github.com/HaziqKhawaja/PriceWatch/blob/main/docs/bot.md)` | User-Agent for all scraper and robots.txt requests. |
| `SCRAPER_ALLOWED_HOSTS` | empty (compose: the three `.mock` aliases) | Hosts exempt from the SSRF private-address block. |
| `SCRAPER_MAX_BYTES` | `5242880` | Maximum response body size. |
| `SCRAPE_INTERVAL_MINUTES` | `360` (was 60) | Base interval between scrapes of one product. |
| `SCRAPE_JITTER_PERCENT` | `10` | ± jitter applied to each product's next scrape. |
| `SCHEDULER_TICK_MINUTES` | `15` | How often the scheduler looks for due products. |
| `ROBOTS_CACHE_HOURS` | `24` | robots.txt cache lifetime. |
| `BLOCK_COOLDOWN_DAYS` | `7` | Retailer cooldown after a block. |
| `BESTBUY_API_KEY` | empty | Enables the Best Buy strategy. |

New dependency: `protego`.

### 16.10 Testing

- **No live network in the test suite** (unchanged): the `responses` mock fails any unmatched request.
- **Fixtures:** real pages are captured manually once (`tests/fixtures/html/real/<retailer>_<case>.html`, and `tests/fixtures/json/bestbuy_*.json`) and trimmed to the relevant markup. Cases: in stock, out of stock, multiple variants, non-USD/CAD, no structured data, CAPTCHA page.
- **Unit tests cover:**
  - robots.txt allow/disallow, wildcards, the `PriceWatch` token, Crawl-delay, and the 4xx/5xx/429 fallbacks
  - SSRF on the first request and on redirect hops, and offsite redirects
  - block detection for each signature, and the cooldown lifecycle
  - each parser and each 16.7 rejection code
  - Shopify variant selection
  - scheduling jitter and failure backoff
  - API key redaction
- **The mock retailers serve a `robots.txt`** that disallows one path, so the end-to-end check exercises robots handling.
- **Manual live check:** `make check-url URL=<url>` runs `python -m app.cli check_url <url>` in the api container. It prints the strategy chosen, the robots decision, crawl delay, HTTP status, and the parsed result or rejection code. It makes one request, writes nothing to the database, and is never run in CI.

### 16.11 Known limitations and risks

- **Big retailers block bots.** Amazon is unsupported without API access. Walmart and Target will often end up `blocked`, and that is the intended outcome of the polite policy, not a bug.
- **Terms of service.** Some retailers' terms forbid automated access even where robots.txt allows it. At personal scale the practical risk is low, but PriceWatch is not designed or intended to run as a public multi-user service against real retailers.
- **Location- and login-dependent prices.** PriceWatch records what an anonymous visitor at the server's location sees.
- **JavaScript-rendered prices** are unsupported. Stores that publish no structured data in the initial HTML are rejected.
- **Markup drift.** Named-retailer scrapers break when sites change. Failures show as `parse_failed` with backoff rather than wrong prices.

Open questions:

- **Amazon:** whether to apply for official API access; until then, rejection stays.
- **Best Buy terms:** history retention and attribution requirements (16.4.3).

### 16.12 Milestones

**S1 — Polite fetch layer.**
- `fetcher.py` implements the user agent, SSRF checks on every hop, manual redirects, size and content-type limits, per-retailer spacing with Crawl-delay, and the response table in 16.3.
- robots.txt via Protego, with caching and RFC 9309 fallbacks; block detection and retailer cooldown.
- Migration from 16.8; `next_scrape_at` scheduling with jitter and failure backoff; `skipped` counts in runs.
- The mock retailers serve a `robots.txt`; the existing mock flows still pass end to end; coverage stays at or above 85%.

**S2 — Real retailers.**
- Generic structured-data parser, Shopify, Best Buy (gated by key), Walmart/Target best-effort, Amazon rejection; the 16.7 error codes on `POST /products`.
- Product status fields in the API; frontend status badges and add-dialog messages; admin unblock endpoint.
- `docs/bot.md`, the README "Responsible scraping" section, `make check-url`, and `.env.example` updated with the 16.9 settings.
- Live check: `make check-url` against at least one real Shopify store and one generic structured-data store returns a parsed price, and a robots-disallowed URL is rejected.

---

## 17. Production Deployment

### 17.1 Topology

```
Browser ──HTTPS──▶ Vercel  <project>.vercel.app
                     │  static Vite build (frontend/dist)
                     │  rewrite /api/* ──HTTPS──▶ Fly.io  <app>.fly.dev
                     │                              one machine: uvicorn + APScheduler
                     │                              └─ TLS ─▶ Neon Postgres 16
```

- **Frontend on Vercel**, project root `frontend/`, framework preset Vite, output `dist`.
- **Backend on Fly.io** from the existing `runtime` Docker target. Exactly **one machine**, always on: the in-process scheduler must run once and must not sleep (section 15).
- **Postgres on Neon** (free tier), reached over TLS through `DATABASE_URL`. Use the **direct** connection string, not the `-pooler` one: one machine with a small SQLAlchemy pool needs no PgBouncer, and the direct connection avoids prepared-statement issues in transaction pooling mode. Neon's URL (`postgresql://...?sslmode=require`) is used as-is: settings rewrite a `postgres://` or `postgresql://` scheme to `postgresql+psycopg://`, because SQLAlchemy would otherwise pick psycopg2, which isn't installed. Pick the Neon region closest to the Fly region. Neon suspends idle compute; `pool_pre_ping=True` (already set) discards dead connections, and the first query after a suspend pays a short cold start.
- **Default domains** for now. Custom domains are future work and need only DNS plus a change to the Vercel rewrite target.
- **Same-origin API.** The browser only talks to the Vercel origin. Vercel forwards `/api/*` to Fly, so the `pw_access`/`pw_csrf` cookies stay first-party (`SameSite=Lax`, host-only, `Secure`), and double-submit CSRF works as it does locally. No CORS configuration is added. The `fly.dev` URL is also reachable directly. That is acceptable because every route already requires auth and CSRF.

### 17.2 Production mode (`APP_ENV`)

New setting `APP_ENV` (`development` | `production`, default `development`). When `production`, settings are validated at startup. The process exits with a single message listing **every** problem if:

- `JWT_SECRET` is shorter than 32 characters or is a known default (`dev-insecure-secret`, `change-me`).
- `COOKIE_SECURE` is not `true`.
- `ADMIN_PASSWORD` is set and is `change-me` or shorter than 12 characters.
- `DATABASE_URL` is the compose default (host `db`, password `pricewatch`).
- `SCRAPER_ALLOWED_HOSTS` or `WEBHOOK_ALLOWED_HOSTS` is non-empty (mock and local exemptions never apply in production).

Also in production mode: `/docs`, `/redoc` and `/openapi.json` are disabled (`make openapi` is unaffected because it calls `app.openapi()` directly).

### 17.3 Auth abuse protection

- **Login:** at most 5 failed attempts per email per 15 minutes, and at most 20 attempts per client IP per 15 minutes. Beyond that, `429` with a `Retry-After` header (seconds) and detail `"Too many login attempts. Try again in N minutes."` (N rounded up, minimum 1, `minute` when N is 1). A successful login clears that email's failure count.
- **Register:** at most 5 per client IP per hour, `429` as above with detail `"Too many sign-up attempts. Try again in N minutes."`. Order: closed (403) is checked first, then the limit.
- **`REGISTRATION_ENABLED`** (default `true`; production launches with it on). When `false`, `POST /auth/register` returns `403` `"Registration is closed"`. The admin account is still seeded from `ADMIN_EMAIL`/`ADMIN_PASSWORD`.
- Counters are in memory. That is correct only because production runs exactly one machine (17.1). Moving to several machines would require moving them to Postgres.
- **Client IP** comes from `X-Forwarded-For` (uvicorn `--proxy-headers --forwarded-allow-ips='*'`, set in the entrypoint). Vercel overwrites that header with the real client IP. A client calling `fly.dev` directly can spoof it, which is why the per-email limit is the real brute-force guard.
- **Frontend:** no code change is needed: both forms already show the server's `detail` as the form error for statuses they don't special-case. Tests cover the `429` and `403` messages.

### 17.4 Vercel configuration (`frontend/vercel.json`)

- Rewrites, in order: `/api/:path*` → `https://<fly-app>.fly.dev/api/:path*`, then `/(.*)` → `/index.html` (SPA fallback; Vercel serves existing static files before rewrites).
- Headers on `/(.*)`: the same `Content-Security-Policy`, `X-Content-Type-Options`, `Referrer-Policy` and `X-Frame-Options` as `nginx.conf`, plus `Strict-Transport-Security: max-age=63072000`.
- `/assets/(.*)`: `Cache-Control: public, max-age=31536000, immutable`.
- `npm run check:csp` also verifies the script hash in `vercel.json`, so nginx, Vercel and `csp-theme-hash.txt` can't drift.
- `nginx.conf` and the `prod` image stay for the local production-like compose run.

### 17.5 Fly configuration (`fly.toml`)

- Build `Dockerfile`, target `runtime`; `internal_port = 8000`; `force_https = true`.
- `auto_stop_machines = "off"`, `min_machines_running = 1`; first deploy uses `fly deploy --ha=false` (Fly otherwise creates two machines, which would run the scheduler twice).
- `release_command = "alembic upgrade head"`: a failed migration aborts the deploy before the running machine is replaced. The entrypoint keeps its own `alembic upgrade head`, which is then a no-op.
- HTTP health check on `GET /health`, every 15s.
- VM `shared-cpu-1x`, 512 MB. Region chosen at launch (suggested `yyz`, Toronto, near both USD and CAD retailers).
- Non-secret env in `fly.toml`: `APP_ENV=production`, `COOKIE_SECURE=true`, `LOG_LEVEL=INFO`. Secrets via `fly secrets set`: `JWT_SECRET`, `DATABASE_URL`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, optional `BESTBUY_API_KEY`.

### 17.6 Local production-like run

`docker-compose.prod.yml` also switches `api` to the `runtime` target (no tests or dev tools in the image). It keeps `APP_ENV=development` and the mocks, because it runs over plain HTTP on localhost.

### 17.7 Runbook (`docs/deploy.md`)

Covers: one-time setup (create the Neon project and copy the direct connection string, `fly launch --no-deploy`, set secrets, `fly deploy --ha=false`, `fly scale count 1`, create the Vercel project with root `frontend/` and set the rewrite target), routine deploys (`fly deploy`, Vercel deploys on push to `main`), rollback (`fly releases` / `fly deploy --image`, Vercel "Promote" of a previous deployment), viewing logs, restoring a backup, and rotating `JWT_SECRET` (logs everyone out). It also covers a smoke-test checklist: health OK, log in as admin, add a real product, the scheduler logs a tick, and the response headers are present.

### 17.8 Known limitations and risks

- **Scraping from a datacenter IP.** Fly egress is still cloud IP space, so some retailers will block it. Under the 16.1 policy, products then go `blocked`. Proxies are out of scope.
- **Single machine.** A deploy or host restart pauses the API and scheduler for under a minute. Missed ticks are caught up because scheduling uses `next_scrape_at`.
- **Database limits.** Neon's free tier has storage and compute-hour caps and limited point-in-time restore. `price_snapshots` grows by one row per product every 6h, so storage will last a long time, but check usage in the Neon console. Moving to a paid plan or another provider is only a `DATABASE_URL` change.

### 17.9 Milestones

**D1 — Production hardening (verifiable locally).**
- 17.2 production-mode validation and docs disabling; 17.3 rate limits, `REGISTRATION_ENABLED` and the frontend messages; proxy headers in the entrypoint.
- `frontend/vercel.json`, the extended `check:csp`, `fly.toml`, the `docker-compose.prod.yml` change, `docs/deploy.md`, `.env.example` and the README deploy section.
- CI: bump `actions/checkout` and `actions/setup-python` off Node 20.
- Tests for every validation rule and limit; coverage stays at or above 85%. The local production-like stack runs, and the `runtime` image starts with `APP_ENV=production` and valid settings and refuses to start with invalid ones.

**D2 — First deploy (live).**
- The user creates the Neon project and runs `fly auth login` and `vercel login`. Then, following `docs/deploy.md`: create the app, set secrets, deploy the backend, create the Vercel project, deploy the frontend.
- The 17.7 smoke test passes on the live URLs. `docs/deploy.md` is corrected for anything that differed in practice.

---

## 18. Email Alerts

### 18.1 Goals and decisions

- Email is a third alert channel, alongside the notification record and the webhook. It goes **only to the account's email address**, and only after that address has been **verified**. Registration is open on the public deploy, so without a check anyone could sign up with a stranger's address and send them alerts.
- **Opt-in per watch.** A new `notify_by_email` flag on each watch, off by default, sits next to `notify_on_restock` and `webhook_url`.
- **Sent immediately.** One email per notification, sent right after the scrape commits, the same way webhooks are. There are no digests and no retries.
- **Generic SMTP** through the standard library's `smtplib`. It works with any provider (Resend, Postmark, SES, Mailgun, Gmail) and needs no new dependency. Local compose catches all mail in **Mailpit**.
- Email is **optional for the server.** When `SMTP_HOST` is empty, email is disabled: the switch is shown but disabled in the UI, and no mail is sent.
- Logging in does **not** require a verified address.

### 18.2 Data model (migration `0005`)

| Table | Column | Type | Notes |
|---|---|---|---|
| users | email_verified_at | timestamptz | NULL = unverified. Existing users (including the seeded admin) start unverified. |
| watches | notify_by_email | boolean | NOT NULL, default false |
| notifications | email_status | text | NULL, CHECK `IN ('sent', 'failed', 'skipped')`. NULL means the watch did not ask for email. |
| notifications | email_error | text | NULL. A reason for `failed` or `skipped`, truncated to 500 characters. |

The existing `delivered`/`delivery_error` columns stay webhook-only.

### 18.3 Configuration

| Variable | Default | Purpose |
|---|---|---|
| `SMTP_HOST` | empty | SMTP server. Empty disables email. |
| `SMTP_PORT` | `587` | |
| `SMTP_USERNAME` | empty | Login is skipped when empty. |
| `SMTP_PASSWORD` | empty | Secret. Never logged. |
| `SMTP_SECURITY` | `starttls` | `starttls`, `ssl` (implicit TLS, usually port 465) or `none` (local Mailpit only). |
| `SMTP_FROM` | `PriceWatch <alerts@localhost>` | The From header, e.g. `PriceWatch <alerts@yourdomain.com>`. Its domain must be verified with the provider. |
| `SMTP_TIMEOUT_SECONDS` | `10` | Timeout for connecting and for each command. |
| `APP_BASE_URL` | `http://localhost:5173` | Public origin of the web app, used to build links in emails. No trailing slash. |

Settings expose an `email_enabled` property (true when `SMTP_HOST` is non-empty).

**Production validation** (added to 17.2) applies only when `SMTP_HOST` is set:
- `SMTP_SECURITY` must not be `none`.
- `APP_BASE_URL` must be `https://` and not localhost.
- `SMTP_FROM` must not be the default.

Compose: a `mailpit` service (`axllent/mailpit`, pinned version) with SMTP on 1025 and its web UI on http://localhost:8025. The `api` service sets `SMTP_HOST=mailpit`, `SMTP_PORT=1025`, `SMTP_SECURITY=none` and `APP_BASE_URL=http://localhost:5173`. Tests run with email disabled unless a test enables it, and never open a real socket.

### 18.4 Signed tokens

Verification and unsubscribe links carry JWTs signed with `JWT_SECRET` (HS256). Each has an `aud` claim, so it can never pass as a session token: `decode_access_token` passes no audience, and PyJWT rejects any token that has one. A test asserts this.

| Purpose | `aud` | Claims | Lifetime |
|---|---|---|---|
| Verify email | `pricewatch:verify-email` | `sub` = user id, `email` = the address being verified | 24 hours |
| Unsubscribe | `pricewatch:unsubscribe` | `sub` = watch id | No expiry |

A verify token is valid only while `email` still matches the user's current address. Verifying an address that is already verified succeeds and changes nothing.

### 18.5 API changes

- `UserRead` (`/auth/me`, register) gains `email_verified: bool` and `email_alerts_available: bool`. The second mirrors `settings.email_enabled`, so the UI can disable the switch.
- `WatchCreate`, `WatchUpdate` and `WatchRead` gain `notify_by_email` (create default `false`; update: omitted means untouched). Turning it on while unverified is allowed, and those alerts are recorded as `skipped`.
- `NotificationRead` gains `email_status` and `email_error`.

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/auth/verify-email/send` | user (CSRF) | Sends a verification link to the user's address. `204` when sent. `409` "Email already verified". `503` "Email is not configured on this server". `429` after 3 sends per user per hour (in memory, like 17.3): "Too many verification emails. Try again in N minutes.", with `Retry-After`. `502` "Could not send the verification email. Try again later." when SMTP fails. |
| POST | `/auth/verify-email` | public | Body `{"token": "..."}`. `204` when verified. `400` "This verification link is invalid or has expired." |
| POST | `/email/unsubscribe?token=...` | public | Turns off `notify_by_email` on the token's watch. `200 {"product_title": str}`, or `{"product_title": null}` when the watch no longer exists. `400` for a bad token. It accepts and ignores an RFC 8058 form body (`List-Unsubscribe=One-Click`), so one-click unsubscribe from mail clients works. Needs no auth and no CSRF: the token is the credential. |

**Register** also sends the verification email automatically when email is enabled. This is best-effort: a failure is logged and does not fail the registration, and the send counts toward the hourly limit.

### 18.6 Sending (`app/services/mailer.py`, `app/services/email_alerts.py`)

- `mailer.send_email(to, subject, text, html, headers=None)` builds a multipart/alternative `EmailMessage` and sends it over one SMTP connection, using `SMTP_SECURITY` and logging in if credentials are set. Any `smtplib`/`OSError` failure becomes `MailError`. CR and LF are removed from the subject, which is capped at 200 characters. It raises `MailError("Email is not configured")` when email is disabled.
- `email_alerts.deliver_email_notifications(db, notification_ids)` runs in `scrape_runs` **after** webhook delivery, in its own `try`. A failure there never fails the scrape or affects the webhook result. For each notification whose watch has `notify_by_email`:
  - email disabled → `skipped`, "Email is not configured"
  - user unverified → `skipped`, "Email address not verified"
  - sent → `sent`, error cleared
  - `MailError` → `failed` with the error text, truncated
  Results are committed once at the end, as webhooks do.
- **Email content** (plain text plus simple inline-styled HTML; all user and retailer text is HTML-escaped):
  - Subject: `Price drop: <title> is now <price>` or `Back in stock: <title>`, using the product's currency format.
  - Body: the notification message, the target price for price drops, a "View on PriceWatch" link (`{APP_BASE_URL}/products/{id}`), the retailer link (product URL), and a footer: "You're getting this because email alerts are on for this watch. Turn them off: {APP_BASE_URL}/unsubscribe?token=…".
  - Headers: `List-Unsubscribe: <{APP_BASE_URL}/api/v1/email/unsubscribe?token=…>` and `List-Unsubscribe-Post: List-Unsubscribe=One-Click`. Vercel and the Vite dev proxy both forward `/api` to the API.
- **Verification email:** subject "Verify your email for PriceWatch", with a link to `{APP_BASE_URL}/verify-email?token=…` that expires in 24 hours.

### 18.7 Frontend

- **Edit Watch sheet:** an "Email alerts" switch (`notify_by_email`) below Restock alerts. The help text depends on state:
  - Email unavailable: the switch is disabled, with "Email isn't set up on this server."
  - Verified: "Email me at <address>."
  - Unverified: "Verify your email to receive these." plus a "Send verification email" link-button. The switch still works.
  - After sending: toast "Verification email sent to <address>". Errors use the server's `detail`.
- **User menu:** when email is available and the address is unverified, an "Email not verified" label and a "Send verification email" item.
- **`/verify-email?token=`** is a public route, outside both RequireAuth and RedirectIfAuthed. It POSTs once on mount and shows "Verifying…", then either "Email verified" (and invalidates `["me"]`) or the error with a hint to send a new link from the account menu. It links to the watchlist, which goes to login if signed out.
- **`/unsubscribe?token=`** is public. It shows "Stop email alerts for this product?" with a confirm button. It does not act on load, because mail scanners prefetch links. Then it shows "Email alerts are off for <title>" or the error.
- **Inbox row:** an email status next to the webhook status. `sent` shows "Emailed", `failed` shows "Email failed", `skipped` shows "Email skipped", and the last two put `email_error` in a tooltip.
- Types are regenerated with `make fe-types`.

### 18.8 Testing

- Unit: the mailer with a fake `smtplib.SMTP`/`SMTP_SSL` (security modes, login, error wrapping, subject sanitizing); email content (escaping, CAD formatting, unsubscribe headers); `deliver_email_notifications` for every status; tokens (expiry, wrong `aud`, email mismatch, a verify token rejected as an access token); settings validation; migration up and down.
- API: verify-email send (204, 409, 503, 429, 502) and confirm (204, 400, idempotent); auto-send on register (and a failure that doesn't break registration); unsubscribe (200, gone watch, 400, form body); watch `notify_by_email` create, update and read; notification fields.
- Frontend: the sheet's switch states and verification send; the user menu item; both new pages (success, error, no auto-action on unsubscribe); inbox email statuses.
- Coverage stays at or above 85%.
- Live: on the compose stack, register, verify through the link caught in Mailpit, enable email on a watch, force a price drop on a mock retailer, and confirm the alert email and a working unsubscribe link in Mailpit.

### 18.9 Known limitations

- No retries: a failed send stays `failed`.
- One SMTP connection per email. That's fine at this scale, and sending runs in the scheduler thread.
- Deliverability (SPF and DKIM) depends on the provider and on verifying the `SMTP_FROM` domain with it. `docs/deploy.md` covers setup.
- There is no way to change the account email, so verify tokens are bound to an address that never changes.

### 18.10 Milestone

**E1 — Email alerts.** Everything above, plus updates to `.env.example`, the README (feature list, configuration table, removing "no email alerts" from the limitations), `docs/deploy.md` (SMTP secrets and setting `APP_BASE_URL` to the Vercel URL) and FRONTEND_SPEC 7.5/7.6. Done when tests and lint pass for backend and frontend and the 18.8 live check passes.

## 19. Website Product Discovery

### 19.1 Goals and decisions

- Besides pasting a single product URL, a user can paste **any page of a store** (homepage, category, collection or search results). PriceWatch lists the products it finds there in a grid, and the user picks which ones to watch.
- **Layered discovery** (19.4). Try Shopify's `products.json` first, then structured data on the page (JSON-LD `ItemList`/`Product` and microdata), then `sitemap.xml`. The first layer that returns any products wins. If none do, the user sees an empty state.
- **Synchronous and capped.** One request runs with a **20-second budget** and returns at most **60 products**. There are no jobs and no polling.
- **Fail fast** on sites we can't use. Unsupported retailers (Amazon, Best Buy without a key), retailers in a block cooldown, and input URLs disallowed by robots.txt return the existing 16.7 errors before any discovery fetches.
- **Seeded bulk add.** Selected products are created from the data discovery already fetched: title, price, stock and image become the first snapshot. The normal scheduler takes over afterwards.
- **Price after adding (G4).** Store homepages rarely carry product data, and new stores allow one fetch per 5 s, so most homepage items come from the sitemap with a title and image but no price. They show "Price after adding". Bulk add creates them without a price, and the scheduler prices them on its next tick at the same politeness. Bulk add checks one product per unverified store first (19.5).
- **The server keeps discovery results.** Bulk add refers to a cached discovery by id. The client never sends titles or prices, so it can't seed made-up data.
- **Company-name suggestions** (19.11): typing a company name instead of a URL suggests that company's own store site. Marketplaces and unusable retailers are filtered out.
- **Product images** are stored on every product (scraped or discovered) and served through a **signed image proxy** (19.6). The CSP stays `img-src 'self' data:`, and retailer hotlink protection doesn't break images.
- **Variants:** a product whose variants have different prices shows one card with a price range and a variant picker. It can't be selected until the user picks a variant (19.5).

### 19.2 Data model (migration `0006`)

| Table | Column | Type | Notes |
|---|---|---|---|
| products | image_url | text | NULL. The retailer's absolute `http(s)` image URL, max 2,048 characters. Never sent to clients as-is (see 19.6). |

`ScrapeResult` gains `image_url: str | None = None`. Each successful scrape updates `products.image_url` when the scraper returns one. A missing image keeps the last known value rather than clearing it.

Image extraction:
- **Structured data:** `Product.image`, which may be a string, a list (take the first entry) or an `ImageObject` (use its `url`/`contentUrl`).
- **Shopify:** the chosen variant's `featured_image`, falling back to the product's first image. Protocol-relative `//cdn.shopify.com/...` URLs get `https:`.
- **Generic fallback:** `<meta property="og:image">`.
- **Walmart/Target:** whatever their structured data provides.
- Relative URLs are resolved against the page URL. Anything that isn't `http(s)` after that (`data:`, `javascript:`) is dropped.

### 19.3 API

New router: `app/api/routes/discovery.py`.

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/discover` | user (CSRF) | Body `{"url": str}`. Runs discovery and returns `DiscoveryRead`. |
| POST | `/discover/{discovery_id}/add` | user (CSRF) | Body `{"items": [{"key": str, "variant_id": str \| null}]}`, 1–60 items. Bulk add (19.5). |
| GET | `/images/{token}` | public | Signed image proxy (19.6). |

**`DiscoveryRead`**

```json
{
  "discovery_id": "b7f3…",          // opaque, 128-bit random, url-safe
  "source_url": "https://shop.example/collections/shoes",
  "domain": "shop.example",
  "strategy": "shopify" | "structured_data" | "sitemap" | null,  // null when nothing was found
  "total_found": 300,               // candidates seen before the cap and budget
  "truncated": true,                // total_found > len(items)
  "expires_at": "2026-11-28T18:15:00Z",
  "items": [DiscoveredItem]
}
```

**`DiscoveredItem`**

| Field | Type | Notes |
|---|---|---|
| key | str | Stable within this discovery (index-based, e.g. `"i12"`). |
| url | str | Normalized and tracking-stripped, as 16.x does for single add. |
| title | str | |
| image_url | str \| null | A proxied, signed path (`/api/v1/images/…`), or null. |
| price | decimal \| null | The lowest variant price. Null when unknown; such items are shown but can't be selected (19.5). |
| price_max | decimal \| null | Set only when variant prices differ. |
| currency | `USD` \| `CAD` | Resolved as in 16.4. Items in other currencies are dropped. |
| in_stock | bool \| null | |
| variants | `[{id, title, price, in_stock}]` \| null | Present only when variant prices differ. |
| watching | bool | The user already watches this URL (or, for variant products, any `?variant=` URL of it). |
| product_id | int \| null | The existing product id when `watching`, so the card can link to it. |

**`/discover` responses**

| Status | When |
|---|---|
| 200 | Discovery ran. `items` may be empty: the UI then shows "We couldn't find products on that page. Try a category page, or add a product URL directly." |
| 400 | The same codes and messages as single add (16.7): `invalid_url`, `unsafe_url`, `offsite_redirect`, `disallowed_by_robots`, `unsupported_retailer` (including Best Buy, which can't be browsed), `api_key_required` (Amazon), and `unsupported_currency` (only when nothing usable is left and at least one candidate was dropped for its currency). |
| 422 | Request body validation only (FastAPI's validation array). |
| 429 | `rate_limited`: more than **10 discoveries per user per hour** (an in-memory `SlidingWindowLimiter`, as in 17.3), with `Retry-After` set. Cache hits and preflight rejections (unsupported retailer, cooldown) don't count. A fetch failure does. |
| 502 | `blocked` (including a retailer already in its cooldown) or `fetch_failed`, but only for the input page itself. Failures in later layers just move on to the next layer. A `blocked` response in a later layer sets the retailer's cooldown and ends the run with whatever was found so far. |

All coded errors use the single-add shape: `{"detail": {"code": str, "message": str}}`.

**Cache.** Results live in memory for **15 minutes**, keyed by `discovery_id`, with a second index on `(user_id, normalized_url)`. Re-submitting the same URL within the window returns the cached result instantly and doesn't count toward the rate limit. `watching` is recomputed on every response. The cache is bounded (LRU, 500 entries) and is per process, which is fine with the single uvicorn worker (17.5).

### 19.4 Discovery pipeline (`app/services/discovery.py`)

All fetches go through the existing `fetch()`, so they get the polite User-Agent, the per-domain `DomainRateLimiter`, block detection, and the SSRF-safe pinned adapter. A single `Deadline` (20 s) is checked before every fetch. When it runs out, the pipeline returns what it has.

1. **Preflight.** Validate and normalize the URL. Look up the retailer: if it exists, run `_check_retailer_usable`. If not, use `NEW_RETAILER_RATE_LIMIT_SECONDS`. Bound scrapers that need API keys (Amazon, Best Buy) are rejected. Check robots.txt for the input URL. Discovery **does not create a `Retailer` row**; bulk add does (19.5).
2. **Fetch the input page** (HTML). This is the only fetch whose failure produces a 502.
3. **Shopify layer.** Runs if `looks_like_shopify(page)`. It goes **first only on a `/collections/<handle>` page**. On any other page it runs **last**, as a fallback after structured data and the sitemap: big Shopify stores refuse `/products.json` (live: 404 Anker, 403 Gymshark, 429 Casper/Brooklinen), and a failed attempt would spend the rate-limit slot the sitemap needs. Fetch `<origin>/collections/<handle>/products.json?limit=60` when the path is under `/collections/<handle>`, otherwise `<origin>/products.json?limit=60`, subject to robots.txt. Map each product as follows: url `<origin>/products/<handle>`, the first image, and variants (price and `available`). The store currency comes from `page_currency(page)`.
4. **Structured-data layer.** Parse every JSON-LD block and microdata scope on the page:
   - `Product` nodes with a URL become items.
   - `ItemList.itemListElement` entries (a `ListItem` with an `item` Product or a bare `url`) become items or URL-only candidates.
   Products without a URL are skipped. A page that is itself a single product page (exactly one `Product`, and its URL is the input) gives a one-item result.
5. **Sitemap layer** (at most **2** sitemap fetches per run):
   - **Root:** from the robots.txt `Sitemap:` lines (de-duplicated, `.gz` skipped), use only the most product-like one, else the first one, else `<origin>/sitemap.xml`. Product-like means the URL contains `product` (strongest), or `prod-`/`prod_`/`/prod`, or the whole words `pdp`, `item(s)` or `sku`.
   - **Index child:** pick **one**, by product-likeness and then **locale**. The page path gives the locale (`/us/en/`, `/en-us/`, `/en/` → US English). Children for that locale (`en-US`, `en_US`, …) rank first, and children for a different locale rank last. This fixed IKEA picking an Estonian sitemap.
   - **Entries** carry the `image:title` and first `image:loc` when present, which Shopify product sitemaps include.
   - Keep same-host URLs that match product patterns (`/products/`, `/product/`, `/p/`, `/dp/`, `/ip/`, and `/items/` for the mocks), up to 500 candidates. `defusedxml` parses the XML (`fetch(expect="xml")`).
   - A sitemap over the fetch size cap is **cut at the cap**, trimmed after its last complete entry, and parsed (`fetch(allow_truncated=True)`). IKEA's 5 MB+ product sitemap still yields 682 entries this way. Gzipped (`.gz`) sitemaps are skipped.
   - Every candidate gets a title: the sitemap's image title, else one derived from the URL slug (`billy-bookcase-white-00263850` → "Billy Bookcase White"). Candidates with no usable title are dropped.
   - A failed feed, robots or sitemap fetch (404/403/429/blocked) only means that layer finds nothing. It **never ends the run or sets a cooldown**. Only the input page and product fetches can do that.
6. **Enrichment is opportunistic.** The candidate list (up to 60) is built first. The *remaining* budget then enriches candidates in order for price, stock, title and image:
   - **Which scraper:** a Shopify product goes through `ShopifyScraper` (one `.js` fetch). If it has several prices, the item gets `variants`. Other products go through `detect` or the retailer's scraper.
   - **What's kept:** a candidate that isn't enriched, or fails enrichment, stays in the result **unpriced**. Only `unsupported_currency` drops it.
   - **Order:** priced items come first, then unpriced, each in sitemap order.
   - **Budget:** no new fetch starts once less than (the domain's spacing + 1 s) is left.
   - **Fetch the page as given:** the input page is fetched exactly as the user gave it (tracking parameters and fragment removed). The normalized form, which drops a trailing slash, is only the cache key. Fetching the normalized form cost IKEA a redirect hop and a whole 5 s slot.
7. **Finish.** De-duplicate by normalized URL. Drop unsupported currencies. Cap at 60. Sign image URLs. Compute `watching`. Store the result in the cache.

The first of layers 3–5 that returns at least one item decides `strategy`. Later layers don't run.

### 19.5 Bulk add (`POST /discover/{id}/add`)

- `404` `discovery_expired`, "These results have expired. Browse the page again.", when the discovery doesn't exist, has expired, or belongs to another user. The same response covers all three, so the endpoint reveals nothing.
- `422` `invalid_selection` (a coded error) for an unknown or duplicate `key`, a missing `variant_id` on a variant product, a `variant_id` that isn't one of the item's variants, or a `variant_id` on an item without variants. An empty list or more than 60 items is a body validation error.
- For each item, in one transaction per item, so one failure never rolls back the others:
  - **Variant URL:** `<url>?variant=<id>`, which the Shopify scraper already honours. The variant's price and stock are used for the seed.
  - **Existing product** with this URL: create the watch if missing. Otherwise the result is `already_watching`.
  - **New product:** create the `Retailer` if needed (as `_scrape_new` does). Its `scraper_key` is `shopify` for the Shopify strategy, or for a structured-data item on a Shopify-looking page with a `/products/<handle>` URL. Otherwise it's the key the scraper chain used, or `generic`. A variant's id becomes `external_id`. Then create the `Product` with the discovered title, price, stock, currency and `image_url`, `last_scraped_at = discovered_at`, `next_scrape_at` from `next_scrape_time`, and one `PriceSnapshot` (`scraped_at = discovered_at`). Finally create the `Watch` with default settings.
  - **Items with `price: null`** are created **without a price**: no snapshot, `last_scraped_at` NULL, `next_scrape_at` now (due on the next scheduler tick), and currency from `resolve_currency(None, url)`. The first successful scrape of a never-scraped product adopts the scraped currency instead of raising `currency_changed`. Every reader (summary, product, trends, history, CSV, alerts) tolerates a product with no snapshots.
  - **One check per unverified store.** An unverified store is one with no successfully scraped product yet. Before creating its unpriced items, bulk add live-scrapes the **first** one with the normal scraper chain:
    - **Success:** that item is seeded with its real price, and the rest are created unpriced.
    - **Structural failure** (no product data, no price, a 404, robots.txt, an offsite redirect, or an unsupported store): every unpriced item of that store fails with `store_unreadable`, "PriceWatch can't read prices from this store's product pages." This happened live with Gymshark, a JavaScript storefront with no structured data.
    - **Temporary failure:** all of them are created unpriced, and the scheduler retries.
    - **`variant_required`:** that one item fails.
  - **Shopify fallback:** when a store's `/products/<handle>.js` returns 404 (custom storefronts), `ShopifyScraper` falls back to the page's own structured data.
- Response `200`:

```json
{
  "added": [ProductWithWatch],
  "already_watching": [ProductWithWatch],
  "failed": [{"key": "i7", "code": "…", "message": "…"}],
  "product_ids": {"i0": 17, "i2": 23}   // item key -> product id, for added + already_watching
}
```

- An unexpected database error on one item becomes `failed` with `add_failed`, so it can't fail the whole request.
- Watches created this way have no target price. Alerts work as they do for single add once the user sets one.
- The add itself isn't rate-limited beyond the 60-item cap. It needs a cached discovery, and creating that is rate-limited.

### 19.6 Image proxy (`app/api/routes/images.py`, `app/services/images.py`)

- **Tokens.** `sign_image_url(url)` returns an HS256 JWT with `aud=pricewatch:image` and `u=<retailer image URL>`, and no expiry, so browsers and CDNs can cache it. It's signed with `JWT_SECRET`. The audience means it can't pass as a session token (same test as 18.4). `ProductRead`, `WatchSummaryRead` and `DiscoveredItem` expose only `"/api/v1/images/<token>"`.
- **`GET /images/{token}`:**
  - `404` for a bad token.
  - Re-run `check_outbound_url` and fetch through the pinned adapter with the polite User-Agent, a 5 s timeout and **no robots check**, because images sit on CDNs and aren't crawling.
  - Follow at most 3 redirects, re-checking each one.
  - Accept only `image/jpeg`, `image/png`, `image/webp`, `image/gif` and `image/avif`, decided by the response `Content-Type`. **SVG is rejected** (it can carry script).
  - Cap the stream at 5 MB.
  - Respond with the bytes and that content type, plus `Cache-Control: public, max-age=86400, immutable`, `X-Content-Type-Options: nosniff`, `Content-Security-Policy: default-src 'none'; sandbox` and `Content-Disposition: inline`.
  - On any upstream failure return `502` with an empty body. The frontend shows a placeholder.
- **In-memory LRU** of recent image bodies (100 MB total) so a grid of 60 doesn't re-fetch on every open.
- The proxy is public: `<img>` loads work without the CSRF header, and the signature is the credential. It can only fetch URLs the server itself signed, so it isn't an open proxy.

### 19.7 Configuration

| Variable | Default | Purpose |
|---|---|---|
| `DISCOVERY_BUDGET_SECONDS` | `20` | Deadline per discovery. |
| `DISCOVERY_MAX_ITEMS` | `60` | Cap per discovery and per bulk add. |
| `DISCOVERY_CACHE_MINUTES` | `15` | Result lifetime. |
| `DISCOVERY_RATE_LIMIT_PER_HOUR` | `10` | Per user. |
| `IMAGE_PROXY_MAX_BYTES` | `5242880` | |

### 19.8 Frontend

See FRONTEND_SPEC 7.3 (Add Product dialog, "Browse a website" tab) and 7.2/7.4 (product images). Types are regenerated with `make fe-types`.

### 19.9 Testing

- **Unit:**
  - Image extraction for each scraper shape (string, list, `ImageObject`, Shopify variant/product, og:image, relative and protocol-relative URLs, `data:` dropped).
  - Each discovery layer against fixture HTML/JSON/XML: Shopify collection and storefront, JSON-LD `ItemList` with full and URL-only entries, microdata, a sitemap index with gzip children, an oversized sitemap.
  - Layer ordering and short-circuiting. The deadline stops enrichment (fake clock).
  - De-duplication, the currency filter, the cap.
  - Cache hit and expiry, and that cache hits don't count toward the limiter.
  - Image tokens: an access token is rejected as an image token and vice versa.
  - Proxy content-type allowlist, SVG rejection, size cap, redirect re-check against private IPs.
  - Migration up and down.
- **API:**
  - `/discover`: 200 with items, 200 empty, 400 for each preflight code, 422, 429 with `Retry-After`, 502.
  - Bulk add: seeded new product, existing product, already watching, variant required/invalid, `price_unknown` fallback and overflow, partial failure isolation, the expired/other-user 404.
  - `image_url` appears on product, watch summary and discovery payloads.
- **Mock retailers** (one per layer):
  - shopalpha `/catalog` (also served at `/`, the URL that site suggestions open): an `ItemList` of full `Product`s (structured data, no enrichment).
  - betamart `/catalog` (also served at `/`): an `ItemList` of URL-only entries (structured data plus enrichment).
  - gammagoods `/`: no product data, but a `Sitemap:` line in robots.txt (the sitemap layer).
  - `deltashop.mock`: a new Shopify-shaped store, not seeded, with `/products.json`, collection feeds and multi-price variants (the Shopify layer and new-domain discovery).
  - All of them serve generated PNG images.
- **Frontend:** see FRONTEND_SPEC 11.
- Coverage stays at or above 85%.
- **Live:** on the compose stack:
  1. Browse a mock listing page. Expect a grid with images and prices.
  2. Select 5 products (including one variant pick) and add them. They appear in the watchlist with images and sparklines that grow after the next scrape.
  3. Re-open the same URL. The cached result returns instantly, and the 5 cards show "Watching".

### 19.10 Known limitations and risks

- **Homepages give mostly unpriced items.** New stores allow one fetch per 5 s, and robots.txt, a redirect hop, the homepage and two sitemap files use most of the 20 s, so 0–2 items get a price during discovery. The rest are priced after adding. Measured on 2026-11-29, real homepages give 60 items each from Gymshark, Casper, IKEA and Anker, and 11 from Brooklinen. Titles derived from SKU-style slugs (Anker: "A8623") are poor until the first scrape replaces them.
- **Some stores can't be tracked at all,** such as JavaScript storefronts with no structured data on product pages (Gymshark). Discovery still lists their products, but the add-time check rejects them with `store_unreadable`.
- Pages that render their product grid with client-side JavaScript and publish no structured data or sitemap return nothing. Headless rendering is out of scope.
- The seed uses discovery-time data. A listing page's price can lag the product page by up to one scrape interval.
- The cache and limiters live in memory: a restart clears them, and they assume one worker.
- Gzipped sitemaps are skipped.
- The Shopify layer asks for at most 60 products, so `total_found` can't show that a larger collection has more.
- Image tokens never expire. Rotating `JWT_SECRET` breaks cached image URLs until the next API response re-signs them.

### 19.11 Site suggestions (autocomplete)

The "Browse a website" field also accepts a **company name**. Typing "anker" opens a dropdown under the field that suggests `anker.com`. Only sites PriceWatch could plausibly browse are listed. Picking one runs discovery on it, and discovery is the full eligibility check (robots.txt, unsupported retailer, finding products).

**Endpoint.** `GET /discover/suggest?q=<text>` (user auth; GET, so no CSRF).
- `q` is trimmed and must be 2–64 characters. Otherwise the response is `422`.
- Input that looks like a URL or a bare domain (it contains `://`, or it matches `label.tld` with no spaces) returns an empty list. The frontend doesn't call the endpoint for that input anyway.

```json
{
  "suggestions": [
    {
      "name": "Anker",
      "domain": "anker.com",
      "url": "https://anker.com/",
      "logo_url": "/api/v1/images/…" | null,   // through the 19.6 proxy
      "region": "US" | "CA" | null,
      "source": "known" | "external"
    }
  ],
  "provider": "none" | "logodev"   // the UI shows the provider's attribution
}
```

`url` is `https://<domain>/`. The exception is known retailers on `SCRAPER_ALLOWED_HOSTS` (the mocks), which get `http://<domain>:8080/`. A known retailer that an external hit also returned keeps its own entry but takes the hit's logo.

At most 8 suggestions are returned.

**Sources, in order:**
1. **Known retailers.** These are the rows in the `retailers` table whose `name` or `domain` starts with `q`, case-insensitive, and that are usable. A retailer is not usable when its scraper needs an API key that isn't configured, when it's in a block cooldown, or when it's inactive. This list is queried live each time, which is cheap.
2. **External provider.** `app/services/site_suggest.py` defines a small adapter interface, `suggest(query) -> list[ProviderHit(name, domain, logo_url)]`. It's selected by `SITE_SUGGEST_PROVIDER`:
   - `none` (default): known retailers only.
   - `logodev`: Logo.dev Brand Search. The request is `GET https://api.logo.dev/v2/search?q=…&method=typeahead&limit=10` with `Authorization: Bearer <SITE_SUGGEST_API_KEY>` (a secret `sk_` key, used server-side only). The response is `{"data": [{"name", "domain", "logo_url"}], …}`. Billing is 1 credit per 1,000 searches. **The free Community plan requires a visible "Logos provided by Logo.dev" link**, which the dropdown shows whenever `provider` is `logodev`.

   The request sends **only the query text**, uses a generic User-Agent, and has a 2 s timeout. Requests go to the fixed provider host, outside the scraper fetch layer. Any failure (non-2xx including 402/429, a timeout, or a malformed body) gives known retailers only and no error. Queries and the key are never logged.

   *Clearout was dropped.* Its "public" autocomplete endpoint returned 401 "Invalid API Token" in a live check on 2026-11-28, despite docs listing no auth, and its response schema is undocumented. It can be added later as another adapter.

**Eligibility filter** (applied to external hits):
- **Never suggested:** marketplaces and resellers (`amazon.*`, `ebay.*`, `etsy.com`, `aliexpress.com`, `temu.com`, `shein.com`, `wish.com`, `alibaba.com`) and non-store domains (`facebook.com`, `instagram.com`, `x.com`, `twitter.com`, `tiktok.com`, `youtube.com`, `linkedin.com`, `wikipedia.org`, `reddit.com`, `pinterest.com`). The list lives in `MARKETPLACE_AND_SOCIAL_DOMAINS`, matched on the registrable domain. Amazon is already rejected as an unsupported retailer, but the denylist keeps it out regardless.
- **Brand match:** a hit is kept only when the query is a prefix of the hit's name or of its domain's first label, ignoring case and non-alphanumerics. A provider that returns a multi-brand retailer for a brand query ("anker" → a big-box store) has that hit dropped. Typing "walmart" still suggests walmart.com.
- **Usable:** a hit whose domain matches an existing retailer that isn't usable is dropped (same rules as source 1).
- **Region:** `.ca` → `CA`, `.us` → `US`, generic TLDs (`.com`, `.shop`, `.store`, …) → `null`. Other two-letter country-code TLDs (`.co.uk`, `.de`, `.com.au`, …) are dropped, except ones commonly used as generic names (`io, co, ai, me, tv, gg, fm, ly, so, to, sh`), because only USD and CAD stores are supported (16.4).
- Domains are normalized (lowercased, `www.` stripped) and de-duplicated by registrable domain. Known results come first. The list is capped at 8.

**Logging.** uvicorn's access log would otherwise record `?q=<typed text>`. A filter (`RedactSuggestQuery`, installed at startup) rewrites the suggest endpoint's lines to `?q=[redacted]`. Logs at the hosting edge (Vercel, Fly) still see full URLs.

**Caching and limits.**
- External results are cached per normalized query for **24 hours** in an in-memory LRU of 2,000 entries. Usability filtering is re-applied when a cached result is served.
- Each user is limited to **60 requests per minute** (`SlidingWindowLimiter`). Over the limit the response is `429` `rate_limited` ("Too many store searches. Try again in N minutes.") with `Retry-After`, and the UI just hides the dropdown. Cache hits count toward the limit too: the debounce keeps the call rate low.
- Logos are signed with `create_image_token`, so they load through the G1 proxy and the CSP stays unchanged.

**Configuration** (added to 19.7):

| Variable | Default | Purpose |
|---|---|---|
| `SITE_SUGGEST_PROVIDER` | `none` | `none` or `logodev`. |
| `SITE_SUGGEST_API_KEY` | empty | Secret Logo.dev key. Required for `logodev`: production refuses to start without it, and elsewhere a missing key falls back to `none` with a warning. Never logged. |
| `SITE_SUGGEST_RATE_LIMIT_PER_MINUTE` | `60` | Per user. |
| `SITE_SUGGEST_CACHE_HOURS` | `24` | |

**Testing.**
- Unit:
  - Each provider adapter against recorded fixture JSON.
  - Provider timeout and error fall back to known-only results.
  - Denylist (including `amazon.ca`/`amazon.co.uk`), brand match (anker vs. a multi-brand retailer, walmart → walmart.com), region mapping and the ccTLD drop, de-duplication and ordering, the cap, URL-like queries returning an empty list.
  - Cache hit and expiry, and that usability is re-checked on a cache hit.
- API: 200, 422 for short and long queries, 429 with `Retry-After`. Known retailers in a cooldown or missing an API key are excluded. `logo_url` is in proxy form.
- Live: with `SITE_SUGGEST_PROVIDER=none`, typing "shop" suggests the seeded `shopalpha.mock`, and picking it runs discovery on its homepage (5 items).

**Known limitations.**
- Suggestion quality depends on the provider. With `none`, only stores someone has already added are suggested.
- A suggestion isn't a promise that the site works. Discovery can still fail on pick, for example when robots.txt disallows it or no products are found, and the user sees the normal 19.3 error.
- The denylist is maintained by hand.

### 19.12 Milestones

**G1 — Product images.** Covers 19.2, 19.6, the `image_url` fields on product and watch-summary schemas, mock retailer images, and FRONTEND_SPEC 7.2/7.4 image changes. Done when tests and lint pass and existing mock products show images in the watchlist and on the product page in the compose stack.

**G2 — Website discovery.** Covers 19.3–19.5 and 19.7, the mock retailer listing, Shopify and sitemap fixtures, FRONTEND_SPEC 7.3 "Browse a website", and README (feature list, configuration table, limitations). Done when tests and lint pass for backend and frontend and the 19.9 live check passes.

**G4 — Homepage discovery.** Covers the live-tested fixes above: the layer order, sitemap root and child selection, truncated sitemaps, sitemap titles and images, slug titles, opportunistic enrichment, fetching the page as given, auxiliary failures never blocking, unpriced bulk add with the per-store check, the Shopify `.js` fallback, and the frontend "Price after adding" / "Checking price…" states. Done when tests and lint pass and real homepages (Gymshark, Casper, IKEA, Anker, Brooklinen) return items locally.

**G3 — Site suggestions.** Covers 19.11 and FRONTEND_SPEC 7.3.1 "Company name suggestions", plus `.env.example` and README updates. It depends on G1 (image proxy for logos) and G2 (the Browse tab). Done when tests and lint pass and the 19.11 live check passes.

The API contract (19.3 schemas) is fixed first, so backend and frontend work on G2 can run in parallel against `openapi.json`.

## 20. Variant Picker

### 20.1 Goals and decisions

- A watched product whose store sells several variants (size, colour…) gets a **Change variant** action on the product page and in the watchlist row menu. It opens a side sheet where the user picks one option per group (Size, Color…) and sees that variant's price and stock before confirming.
- It fixes the G4 dead end: a multi-price product added from a sitemap fails its first scrape with `variant_required`, and the user had to delete it and paste a variant URL. Such products now show **Pick a variant** instead.
- **Shopify stores only.** One `/products/<handle>.js` fetch lists every variant with its options, price and stock, and `?variant=<id>` URLs are tracked reliably. Generic structured-data stores keep the 16.7 `variant_required` message ("paste the URL of a specific variant").
- **Each variant is its own product** (its own URL `…/products/<handle>?variant=<id>`, snapshots and history), as today.
- **Changing variant moves the watch.** The watch points at the chosen variant's product. Target price, restock/email/webhook settings and `active` carry over. The price alert re-arms (`price_alert_active = false`). Past notifications stay on the watch. The chart shows the new variant's history, which is empty if nobody tracked it before.
- No migration.

### 20.2 Eligibility (`supports_variants`)

`ProductRead` and `WatchProduct` gain a computed `supports_variants: bool`. It is true when the product's retailer has `scraper_key == "shopify"` and the URL has a `/products/<handle>` path (`product_handle(url)`). Headless Shopify stores whose `.js` endpoint is missing are detected as `generic`, so they are not eligible. A Shopify product with a single variant is still eligible, and the sheet explains there is nothing to change.

### 20.3 API

**`GET /api/v1/products/{product_id}/variants` → `ProductVariantsRead`** (any signed-in user, like `GET /products/{id}`).

```
ProductVariantsRead {
  product_id: int
  title: str                    # the Shopify product title (no variant suffix)
  currency: "USD" | "CAD"       # the product's currency (.js publishes none)
  current_variant_id: str|null  # ?variant= of this product's URL; the only variant's id when there is one; else null
  options: [{ name: str, values: [str] }]          # Shopify option groups, in store order; [] when the product only has "Title"/"Default Title"
  variants: [{ id: str, title: str, options: [str], price: Money, in_stock: bool|null, image_url: ImageURL }]
}
```

- `variants[].options` holds `option1..option3` in the same order as `options`. Variants with unreadable prices are skipped. Zero usable variants → `409 variants_unavailable`.
- **Fetching:** one `.js` fetch through the normal fetcher with the retailer's domain and `rate_limit_seconds` (robots, SSRF pinning and block detection as for scrapes). A retailer in cooldown or inactive → the 16.7 errors (`_check_retailer_usable`). A blocked response sets the retailer cooldown (`mark_blocked`). Fetch errors map through `map_scrape_error`. A `.js` 404 (headless store) → `409 variants_unavailable` "This store doesn't publish its variants."
- Not eligible (20.2) → `409 variants_unsupported` "Variant picking is only available for Shopify stores."
- **Cache:** an in-memory LRU keyed by the product's base URL (origin + `/products/<handle>`), so every variant of a product shares one entry. The TTL is 10 minutes, with at most 500 entries.
- **Rate limit:** live fetches (cache misses) count against `VARIANTS_RATE_LIMIT_PER_HOUR` (default 30) per user. Over the limit → `429 rate_limited` with `Retry-After`. Cache hits are free.
- Errors use the `{code, message}` detail shape of 16.7.

**`POST /api/v1/watches/{watch_id}/variant` `{ variant_id: str }` → `ProductWithWatch`** (the target product plus the moved watch).

1. The watch must belong to the user (else 404). Its product must be eligible (else `409 variants_unsupported`).
2. Load the variant list (the cache, else one fetch, as above). An unknown `variant_id` → `422 invalid_variant`.
3. Target URL: `<scheme>://<host>/products/<handle>?variant=<id>`. Other query parameters are dropped, then the URL is normalized like a pasted product URL.
4. If the target URL is the watch's current product URL, return it unchanged (200).
5. If the user already watches the target product through another watch → `409 already_watching` "You're already watching this variant."
6. The target product is the existing `Product` with that URL, or a new one **seeded from the variant data** (no extra scrape), through `create_product`:
   - title: "<product title> — <variant title>", or just the product title when the variant title is "Default Title";
   - price and `in_stock` from the variant, `external_id` the variant's `sku` or else its id;
   - `image_url` the variant's image, else the product's;
   - currency: the current product's currency;
   - a first snapshot.
7. Move the watch (`product_id`), set `price_alert_active = false`, commit, and return 200.

The old product stays (other users may watch it, and its history is kept). Unwatched products keep being scraped, as after `DELETE /watches/{id}` today (20.7).

### 20.4 Scraper changes

- `ShopifyScraper.parse_product_json(body, variant=id)`: when a variant is requested, the product has more than one variant, and the variant title isn't "Default Title", the result title is "<product title> — <variant title>". Existing `?variant=` products pick up the suffix on their next scrape.
- New `parse_variants_json(body) -> ShopifyVariants` (in `app/scrapers/shopify.py`) returns the `.js` data as option groups plus variants (id, title, options, price, available, image, sku). Option names come from `options` (a list of strings, or of `{name, values}` objects). It is shared by the variants endpoint.
- Discovery bulk add with a variant (19.5) seeds the same "<title> — <variant title>" title.

### 20.5 Configuration

| Variable | Default | Notes |
|---|---|---|
| `VARIANTS_RATE_LIMIT_PER_HOUR` | 30 | Live `.js` fetches per user per hour for the variants endpoint |

### 20.6 Testing

- Unit: `parse_variants_json` (string and object `options`, missing options, "Default Title", bad prices skipped, cents → Money, images) and the title suffix in `parse_product_json`.
- Service and API with mocked fetch:
  - eligibility, the cache shared across variants, the rate limit counting only misses, and the error mapping (cooldown, blocked → cooldown, 404 → `variants_unavailable`, generic store → `variants_unsupported`);
  - the move: settings kept, alert re-armed, existing target product reused, new one seeded with a snapshot, `already_watching`, `invalid_variant`, no-op on the same variant, another user's watch → 404;
  - a `variant_required` product moved to a variant.
- Mock: `deltashop.mock` gains a two-option product ("Basecamp Tent", Size × Color, one combination missing and one sold out). Its `.js` publishes `options` and `option1`/`option2`, and its existing products publish their single option. Single-variant products use the real Shopify variant title "Default Title".
- **Live check:**
  1. Discover `http://deltashop.mock:8080/collections/all`.
  2. Bulk-add a tent variant, then change it to another combination from the product page.
  3. Confirm the watch keeps its target price and the URL carries the new `?variant=`.
  4. Do the same from the watchlist row menu.

### 20.7 Known limitations

- Only Shopify stores (20.1). Generic stores with per-offer URLs are future work.
- ~~Pasting a multi-price Shopify URL fails with `variant_required`~~: solved in V2 (20.9).
- ~~Unwatched products are still scraped~~: solved in V2 (20.10).

### 20.8 Milestone

**V1 — Variant picker.** Covers 20.2–20.6 and FRONTEND_SPEC 7.9. Done when backend and frontend tests and lint pass and the 20.6 live check passes.

**V2 — Picker on add, and no checks for unwatched products.** Covers 20.9–20.11 and FRONTEND_SPEC 7.3 "Pick a variant on add". Done when tests and lint pass and the 20.11 live check passes.

### 20.9 Pick a variant when adding (V2)

The Add Product dialog offers the picker instead of a dead-end error when a pasted Shopify product URL has variants with different prices. Products are created only once a variant is picked.

- `ParseError` gains `variants` (a `ShopifyVariants` or `None`). When `ShopifyScraper.scrape` raises `variant_required` (several prices with no `?variant=`, or a `?variant=` that doesn't exist), it attaches `parse_variants_json(body, api_url)` before re-raising. If that parse fails, `variants` stays `None`. This covers both the known-retailer path and `detect()` for new domains.
- `POST /products` turns that error into `400` with detail `AddProductErrorDetail {code: "variant_required", message: "This product has several variants. Pick one to add it.", variants: VariantChoices}`:
  - `title`: the product title, with no variant suffix;
  - `currency`: `resolve_currency(None, url)`, because `.js` publishes none;
  - `options` and `variants` as in 20.3.
  
  Each `ProductVariant` now carries `url` (`<origin>/products/<handle>?variant=<id>`), and the 20.3 variants endpoint fills it too. Without variant data (generic stores), the error is unchanged and has no `variants` key. `AddProductErrorBody` is declared as the 400/502 response model of `POST /products` so the client gets typed details.
- The picked variant is added with a normal `POST /products {url: variant.url}`. That scrapes it as usual: one or two more polite fetches, usually no wait because the user takes a few seconds to pick.
- The parsed list is also put in the variants cache (20.3), so a later Change variant on the new product needs no fetch.

### 20.10 Unwatched products aren't checked (V2)

- The scheduler only checks products with **at least one watch**, active or paused. Paused watches only silence alerts, so their history keeps filling.
- The rule is one `EXISTS (watches.product_id = products.id)` condition. It applies in `has_due_products`, in the due-products query, and in manual admin runs (`due_only=False`).
- Unwatched products and their history are kept. A watch added later (pasted URL, Browse a website, Watch this product, Change variant) makes the product due again right away, because its `next_scrape_at` stayed in the past while it was skipped. It gets refreshed on the next scheduler tick.
- Admin `scrape-runs` counts only include watched products.

### 20.11 Testing (V2)

- Unit: `ShopifyScraper.scrape` attaches variants on both `variant_required` paths, and a bad body leaves `variants` as `None`.
- API:
  - the `POST /products` 400 for a multi-price Shopify URL, on a known retailer and on a new domain via `detect()`, carries `variants` with URLs, and adding a `variant.url` afterwards succeeds;
  - a generic store's `variant_required` has no `variants`;
  - the variants cache is primed by the failed add.
- Scheduler: unwatched products are skipped (due and manual runs), paused-only products are checked, and re-watching makes a skipped product due.
- **Live check:**
  1. Paste `http://deltashop.mock:8080/products/basecamp-tent` in Add Product and pick 2-Person / Sand. It's added at $204.
  2. Delete that watch, trigger an admin scrape run, and confirm the product isn't attempted.
