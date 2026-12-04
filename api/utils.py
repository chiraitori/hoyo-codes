from __future__ import annotations

import tomllib
from pathlib import Path

import aiofiles
import aiohttp
import orjson

from api.config import settings
from api.database import Game


async def get_cookies(game: Game) -> str | None:
    try:
        async with aiofiles.open("cookies.json", encoding="utf-8") as f:
            data = orjson.loads(await f.read())
    except FileNotFoundError:
        return None

    return data.get(game.value) or data.get(Game.genshin.value)


async def set_cookies(game: Game, cookies: str) -> None:
    cookies_path = Path("cookies.json")
    data: dict[str, str] = {}
    try:
        async with aiofiles.open(cookies_path, encoding="utf-8") as f:
            raw = await f.read()
            if raw.strip():
                data = orjson.loads(raw)
    except FileNotFoundError:
        data = {}

    data[game.value] = cookies
    async with aiofiles.open(cookies_path, "w", encoding="utf-8") as f:
        await f.write(orjson.dumps(data, option=orjson.OPT_INDENT_2).decode("utf-8"))


async def get_game_uids() -> dict[str, int]:
    try:
        async with aiofiles.open("uids.json", encoding="utf-8") as f:
            data = orjson.loads(await f.read())
    except FileNotFoundError:
        return {}

    return data


async def get_project_version() -> str:
    try:
        async with aiofiles.open("pyproject.toml", "rb") as f:
            data = tomllib.loads((await f.read()).decode("utf-8"))
    except FileNotFoundError:
        return "unknown"

    try:
        return str(data["project"]["version"])
    except KeyError:
        return "unknown"


async def send_discord_webhook(message: str, *, url: str) -> bool:
    async with (
        aiohttp.ClientSession() as session,
        session.post(url, json={"content": message}) as resp,
    ):
        return resp.status == 204


async def send_alert(message: str) -> bool:
    if settings.alert_webhook is None:
        return False

    return await send_discord_webhook(message, url=settings.alert_webhook)


async def send_new_codes(codes: list[str], *, game: Game) -> bool:
    if not codes:
        return False

    webhook_url: str | None = None
    redeem_url: str | None = None

    if game is Game.genshin:
        webhook_url = settings.gi_new_code_webhook
        redeem_url = "https://genshin.hoyoverse.com/en/gift?code={code}"
    elif game is Game.hkrpg:
        webhook_url = settings.hsr_new_code_webhook
        redeem_url = "https://hsr.hoyoverse.com/gift?code={code}"
    elif game is Game.nap:
        webhook_url = settings.zzz_new_code_webhook
        redeem_url = "https://zenless.hoyoverse.com/redemption?code={code}"
    elif game is Game.hyg:
        webhook_url = settings.hyg_new_code_webhook
        redeem_url = "https://planet.hoyoverse.com/en-us/redeem?code={code}"

    if webhook_url is None:
        return False

    if redeem_url is not None:
        message = "\n".join(f"* [{code}]({redeem_url.format(code=code)})" for code in codes)
    else:
        message = "\n".join(
            f"* `{code}` (In-game: Settings → Account → Redemption Code)" for code in codes
        )
    return await send_discord_webhook(message, url=webhook_url)
