# MongoDB Setup for hoyo-codes

This fork replaces upstream Prisma + PostgreSQL with native **PyMongo `AsyncMongoClient`** (`pymongo>=4.10.0`) so you can run `hoyo-codes` directly on MongoDB (local, Docker, or MongoDB Atlas) alongside full **Petit Planet (`hyg`)** support.

## 1. MongoDB Options

### Option A: Docker Compose (Recommended)
`docker-compose.yml` already bundles `mongo:8` with `hoyo-codes`:

```bash
docker compose up -d --build
```

### Option B: Existing Local MongoDB or MongoDB Atlas
Create `.env` from `.env.example`:

```env
# Local MongoDB
MONGODB_URI=mongodb://localhost:27017/hoyo_codes
MONGODB_DB_NAME=hoyo_codes

# Or MongoDB Atlas
# MONGODB_URI=mongodb+srv://<user>:<password>@<cluster>.mongodb.net/hoyo_codes?retryWrites=true&w=majority
# MONGODB_DB_NAME=hoyo_codes

HOST=0.0.0.0
PORT=1078
API_TOKEN=change-me
```

> Legacy variable names `MONGODB_URL`, `DATABASE_URL` (when starting with `mongodb://` or `mongodb+srv://`), and `DATABASE_NAME` are also accepted automatically.

## 2. Install & Run Locally

```bash
uv sync
uv run python run.py
```

The API listens on `http://127.0.0.1:1078` by default (`GET /health` returns `{"status": "ok", "database": "mongodb"}`).

## 3. Collections & Schema

Indexes are created automatically on startup (`Database.connect()`):

### Collection: `redeem_codes`
```json
{
  "id": 1,
  "code": "PTPL1204",
  "game": "hyg",
  "status": "OK",
  "rewards": "Curio Sea Whistle x10",
  "expires_at": 1798941600
}
```
- Unique index on `(code, game)`
- Unique index on `id`
- Compound index on `(game, status, id)`
- Supported `game` values: `genshin`, `hkrpg`, `honkai3rd`, `nap`, `tot`, `hyg` (`Petit Planet`)

### Collection: `counters`
Stores the atomic sequence counter (`_id: "redeem_codes"`) so every document receives an auto-increment integer `id` matching upstream `hoyo-codes` JSON responses.

## 4. Managing Petit Planet (`hyg`) Codes

Petit Planet redeems codes in-game (`Menu → Settings → Account → Redemption Code`), so `hyg` does **not** require cookies or UIDs in `cookies.json` / `uids.json`. Codes are fetched from HoYoLAB (`game_id=10`) or added manually with optional `rewards` and `expires_at` (Unix timestamp in seconds):

```bash
curl -X POST http://127.0.0.1:1078/codes \
  -H "Authorization: Bearer change-me" \
  -H "Content-Type: application/json" \
  -d '{
    "code": "PTPL1204",
    "game": "hyg",
    "rewards": "Curio Sea Whistle x10",
    "expires_at": 1798941600
  }'
```

Timed codes with `expires_at` are automatically flipped to `NOT_OK` during `check_codes` once expired.

## 5. Connecting `New-code-sender`

In your Discord bot's `.env`:

```env
# Use this fork for Petit Planet only (keep seria.moe for other games):
PETIT_PLANET_CODES_API_URL=http://127.0.0.1:1078/codes?game=hyg

# Or route ALL games through your self-hosted MongoDB fork:
# CODES_API_BASE_URL=http://127.0.0.1:1078
```
