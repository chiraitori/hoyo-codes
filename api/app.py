from __future__ import annotations

import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import BackgroundTasks, FastAPI, HTTPException, Response, Security
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.errors import DuplicateKeyError

from .codes.status_verifier import supports_web_verification, verify_code_status
from .codes.task import check_codes as run_check_codes
from .codes.task import update_codes as run_update_codes
from .config import settings
from .database import CodeStatus, Database, Game
from .logging import setup_logging
from .models import CreateCode, UpdateCode  # ruff: ignore[typing-only-first-party-import]
from .repository import RedeemCodeRepository
from .utils import get_cookies, get_project_version

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator


scheduler = AsyncIOScheduler()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    """Manage MongoDB connection and APScheduler lifecycle."""
    await Database.connect()

    scheduler.add_job(
        run_update_codes,
        "interval",
        hours=1,
        id="update_codes",
        replace_existing=True,
    )
    scheduler.add_job(
        run_check_codes,
        "cron",
        hour=1,
        minute=30,
        timezone="Asia/Taipei",
        id="check_codes",
        replace_existing=True,
    )
    if not scheduler.running:
        scheduler.start()

    try:
        yield
    finally:
        if scheduler.running:
            scheduler.shutdown()
        await Database.disconnect()


setup_logging()
app = FastAPI(
    lifespan=lifespan,
    servers=[
        {"url": "http://127.0.0.1:1078", "description": "Local development server"},
    ],
)
security = HTTPBearer(auto_error=True)


async def validate_token(  # ruff: ignore[unused-async]
    credentials: HTTPAuthorizationCredentials = Security(security),  # ruff: ignore[function-call-in-default-argument]
) -> str:
    """Validate bearer token."""
    expected = settings.api_token
    if not expected or not secrets.compare_digest(credentials.credentials, expected):
        raise HTTPException(status_code=401, detail="Invalid API token")
    return credentials.credentials


@app.get("/")
async def root() -> Response:
    html_path = Path(__file__).parent.parent / "index.html"
    return FileResponse(html_path)


@app.get("/health")
async def health_check() -> Response:
    return JSONResponse(content={"status": "ok", "database": "mongodb"})


@app.get("/favicon.ico")
def get_favicon() -> Response:
    return Response(status_code=204)


@app.get("/codes")
async def get_codes(game: Game) -> Response:
    codes = await RedeemCodeRepository.find_many(game=game, status=CodeStatus.OK)
    return JSONResponse(
        content={"codes": [code.to_api_dict() for code in codes], "game": game.value}
    )


@app.get("/games")
async def get_games() -> Response:
    return JSONResponse(content={"games": [game.value for game in Game]})


@app.get("/version")
async def get_version() -> Response:
    version = await get_project_version()
    return JSONResponse(content={"version": version})


@app.post("/codes", dependencies=[Security(validate_token)])
async def create_code(code: CreateCode) -> Response:
    existing = await RedeemCodeRepository.find_first(code.code, code.game)
    if existing is not None:
        raise HTTPException(status_code=400, detail="Code already exists")

    if code.status is not None:
        status = code.status
    elif code.skip_verify or not supports_web_verification(code.game):
        status = CodeStatus.OK
    else:
        cookies = await get_cookies(code.game)
        if cookies is None:
            raise HTTPException(status_code=400, detail=f"No cookies set for {code.game.value!r}")
        status, _ = await verify_code_status(cookies, code.code, code.game)

    try:
        created = await RedeemCodeRepository.create(
            code=code.code,
            game=code.game,
            status=status,
            rewards=code.rewards,
            expires_at=code.expires_at,
        )
    except DuplicateKeyError as exc:
        raise HTTPException(status_code=400, detail="Code already exists") from exc

    return JSONResponse(content=created.to_api_dict(), status_code=201)


@app.patch("/codes/{code_id}", dependencies=[Security(validate_token)])
async def update_code(code_id: int, payload: UpdateCode) -> Response:
    fields = payload.model_fields_set
    updated = await RedeemCodeRepository.update_by_id(
        code_id,
        status=payload.status if "status" in fields else None,
        rewards=payload.rewards if "rewards" in fields else None,
        **({"expires_at": payload.expires_at} if "expires_at" in fields else {}),
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Code not found")
    return JSONResponse(content=updated.to_api_dict())


@app.delete("/codes/{code_id}", dependencies=[Security(validate_token)])
async def delete_code(code_id: int) -> Response:
    deleted = await RedeemCodeRepository.delete_by_id(code_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Code not found")
    return Response(status_code=204)


@app.post("/update-codes", dependencies=[Security(validate_token)])
async def update_codes_endpoint(background_tasks: BackgroundTasks) -> Response:
    background_tasks.add_task(run_update_codes)
    return Response(status_code=202)


@app.post("/check-codes", dependencies=[Security(validate_token)])
async def check_codes_endpoint(background_tasks: BackgroundTasks) -> Response:
    background_tasks.add_task(run_check_codes)
    return Response(status_code=202)


@app.post("/check-code", dependencies=[Security(validate_token)])
async def check_code_endpoint(code: str, game: Game) -> Response:
    if not supports_web_verification(game):
        return JSONResponse(content={"status": CodeStatus.OK.value, "redeemed": False})

    cookies = await get_cookies(game)
    if cookies is None:
        raise HTTPException(status_code=400, detail=f"No cookies set for {game.value!r}")

    status, redeemed = await verify_code_status(cookies, code.strip().upper(), game)
    return JSONResponse(content={"status": status.value, "redeemed": redeemed})
