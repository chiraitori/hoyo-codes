# hoyo-codes (MongoDB + Petit Planet Fork)

API to fetch, verify, and serve gift codes for HoYoverse games.
Forked from [seriaati/hoyo-codes](https://github.com/seriaati/hoyo-codes) (synced with `v2.4.4`), migrated from **Prisma + PostgreSQL → MongoDB** (`pymongo.AsyncMongoClient`), and extended with **Petit Planet (`hyg`)** support.

## What's Changed in This Fork

- **MongoDB Native Async Backend**: Uses `pymongo.AsyncMongoClient` (`pymongo>=4.10.0`) with zero Prisma/PostgreSQL dependency, while keeping 100% upstream wire compatibility (integer auto-increment `id` via MongoDB `counters`).
- **Petit Planet (`hyg`) Support**:
  - Endpoint: `GET /codes?game=hyg`
  - HoYoLAB source (`game_id=10`) configured in `api/codes/sources.py`
  - In-game-only verification bypass (`hyg` does not require HoYoLAB web cookies/UIDs)
  - Supports `rewards`, `status`, `expires_at` (Unix timestamp), and `skip_verify` on `POST /codes`, plus `PATCH /codes/{code_id}` for editing existing codes
  - Automatic expiry handling for timed codes (`expires_at`) inside `check_codes`

## Endpoints

### Public
- `GET /` — Minimal web UI listing active codes (including Petit Planet)
- `GET /health` — Health check (`{"status": "ok", "database": "mongodb"}`)
- `GET /games` — Supported game keys (`genshin`, `hkrpg`, `honkai3rd`, `nap`, `tot`, `hyg`)
- `GET /version` — API version
- `GET /codes?game=<game>` — Active (`OK`) codes for a game:
  - Genshin Impact: `/codes?game=genshin`
  - Honkai: Star Rail: `/codes?game=hkrpg`
  - Zenless Zone Zero: `/codes?game=nap`
  - Petit Planet: `/codes?game=hyg`
  - Honkai Impact 3rd: `/codes?game=honkai3rd` **[DEPRECATED]**
  - Tears of Themis: `/codes?game=tot` **[DEPRECATED]**

### Authenticated (`Authorization: Bearer <API_TOKEN>`)
- `POST /codes` — Add a code (optionally with `rewards`, `status`, `expires_at`, `skip_verify`)
- `PATCH /codes/{code_id}` — Update `rewards`, `status`, or `expires_at` of an existing code
- `DELETE /codes/{code_id}` — Delete a code by integer `id`
- `POST /update-codes` — Trigger scheduled code fetch & save immediately
- `POST /check-codes` — Trigger code verification + timed expiry check immediately
- `POST /check-code?code=...&game=...` — Check status of a single code

See `/docs` when running the server for full OpenAPI documentation.

## Scheduled Tasks

Built-in `APScheduler` runs automatically inside the FastAPI lifespan:
- `update_codes` every **1 hour** (with `hyg` + upstream games)
- `check_codes` every **1 day** (re-verifies active web-redeemable codes and expires timed `expires_at` codes)

## Self-Hosting

### Option 1: Docker Compose (MongoDB Included)

1. Copy `.env.example` or edit `docker-compose.yml` (set a strong `API_TOKEN`).
2. Create `cookies.json` and `uids.json` (required for Genshin / HSR / ZZZ verification; optional if you only run Petit Planet `hyg`).
3. Start the stack:

```bash
docker compose up -d --build
```

The API will be available at `http://localhost:1078`.

### Option 2: Run Locally with `uv` + Existing MongoDB / Atlas

1. Copy `.env.example` to `.env` and set `MONGODB_URI`, `MONGODB_DB_NAME`, and `API_TOKEN`.
2. Install dependencies and run:

```bash
uv sync
uv run python run.py
```

See [MONGODB_SETUP.md](MONGODB_SETUP.md) for detailed MongoDB local/Docker/Atlas setup and `New-code-sender` integration instructions.

### `cookies.json` & `uids.json` Format

Required for web-verified games (`genshin`, `hkrpg`, `nap`):

```json
// cookies.json
{
  "genshin": "stoken=...; ltoken_v2=...; ltuid_v2=...",
  "hkrpg": "...",
  "nap": "..."
}
```

```json
// uids.json
{
  "genshin": 123456789,
  "hkrpg": 987654321,
  "nap": 192837465
}
```

> Note: Petit Planet (`hyg`), Honkai Impact 3rd (`honkai3rd`), and Tears of Themis (`tot`) redeem codes in-game and do not require entries in `cookies.json` or `uids.json`.

### Environment Variables

- `MONGODB_URI` (or `MONGODB_URL` / `DATABASE_URL`): MongoDB connection string (default: `mongodb://localhost:27017`)
- `MONGODB_DB_NAME` (or `DATABASE_NAME`): Database name (default: inferred from URI path or `hoyo_codes`)
- `API_TOKEN`: Bearer token for protected endpoints
- `HOST`: Bind host (default: `127.0.0.1`)
- `PORT`: Bind port (default: `1078`)
- `PROXY_URL`: Optional proxy URL for outbound requests
- `DISCORD_WEBHOOK_URL`: Optional error alert webhook
- `GI_NEW_CODE_WEBHOOK`, `HSR_NEW_CODE_WEBHOOK`, `ZZZ_NEW_CODE_WEBHOOK`, `HYG_NEW_CODE_WEBHOOK`: Optional Discord webhooks for newly discovered codes

## Development & Tests

```bash
uv sync --dev
uv run ruff check .
uv run pytest
```
