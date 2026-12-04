from __future__ import annotations

import asyncio
import os
from typing import Final

import aiohttp
import genshin
from loguru import logger

from api.database import CodeStatus, Game
from api.repository import RedeemCodeRepository
from api.utils import get_game_uids, set_cookies

HYG_GAME_BIZ: Final[str] = "hyg_global"
HYG_REDEEM_URL: Final[str] = "https://hyg-sdk-os.hoyoverse.com/common/apicdkey/api/webExchangeCdkey"
HYG_ROLES_URL: Final[str] = "https://api-account-os.hoyoverse.com/account/binding/api/getUserGameRolesByCookieToken"
HYG_INVALID_RETCODES: Final[frozenset[int]] = frozenset({-2001, -2003, -2004, -2005, -2006, -2014, -2024})
HYG_CLAIMED_RETCODES: Final[frozenset[int]] = frozenset({0, -2017})

GAME_TO_GENSHIN_GAME: Final[dict[Game, genshin.Game]] = {
    Game.genshin: genshin.Game.GENSHIN,
    Game.honkai3rd: genshin.Game.HONKAI,
    Game.hkrpg: genshin.Game.STARRAIL,
    Game.nap: genshin.Game.ZZZ,
    Game.tot: genshin.Game.TOT,
}

# Games whose codes don't require mandatory genshin.py verification to be saved.
IN_GAME_ONLY_GAMES: Final[frozenset[Game]] = frozenset({Game.hyg, Game.honkai3rd, Game.tot})


def supports_web_verification(game: Game) -> bool:
    return game in GAME_TO_GENSHIN_GAME and game not in IN_GAME_ONLY_GAMES


async def _resolve_hyg_region(cookies: str, uid: int) -> str:
    env_region = os.getenv("HYG_REGION", "").strip()
    if env_region:
        return env_region

    try:
        async with (
            aiohttp.ClientSession(headers={"Cookie": cookies}) as session,
            session.get(
                HYG_ROLES_URL,
                params={"game_biz": HYG_GAME_BIZ},
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp,
        ):
            payload = await resp.json()
            for role in (payload.get("data") or {}).get("list") or []:
                if str(role.get("game_uid")) == str(uid) and role.get("region"):
                    return str(role["region"])
    except Exception as exc:
        logger.warning(f"Could not auto-detect Petit Planet region for UID {uid}: {exc}")

    return "prod_official_asia"


async def _request_hyg_redemption(
    cookies: str, uid: int, region: str, code: str
) -> dict[str, object] | None:
    params = {
        "uid": str(uid),
        "region": region,
        "lang": "en",
        "cdkey": code,
        "game_biz": HYG_GAME_BIZ,
    }
    try:
        async with (
            aiohttp.ClientSession(headers={"Cookie": cookies}) as session,
            session.get(
                HYG_REDEEM_URL,
                params=params,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp,
        ):
            data = await resp.json()
            return data if isinstance(data, dict) else None
    except Exception as exc:
        logger.warning(f"Petit Planet verification request failed for {code!r}: {exc}")
        return None


async def verify_hyg_code_status(cookies: str | None, code: str) -> tuple[CodeStatus, bool]:
    game_uids = await get_game_uids() if cookies else {}
    uid = game_uids.get(Game.hyg.value)
    if not cookies or uid is None:
        logger.info("No cookies/UID configured for 'hyg'; assuming Petit Planet code is valid.")
        return CodeStatus.OK, False

    region = await _resolve_hyg_region(cookies, uid)
    payload = await _request_hyg_redemption(cookies, uid, region, code)
    if payload is None:
        return CodeStatus.OK, False

    retcode = int(str(payload.get("retcode", -9999)))
    if retcode == -2016:
        await asyncio.sleep(60)
        return await verify_hyg_code_status(cookies, code)
    if retcode in HYG_CLAIMED_RETCODES:
        return CodeStatus.OK, True
    if retcode in HYG_INVALID_RETCODES:
        return CodeStatus.NOT_OK, True

    logger.warning(
        f"Unexpected Petit Planet verification response for {code!r}: "
        f"retcode={retcode}, message={payload.get('message')!r}"
    )
    return CodeStatus.OK, False


async def same_family_code_exists(code: str, game: Game) -> bool:
    if game is not Game.nap or not code.startswith("ZZZ"):
        return False

    prefix = code[:5]  # ZZZXX
    if len(prefix) != 5 or not prefix[3:].isdigit():
        return False

    existing_codes = await RedeemCodeRepository.find_same_family_codes(
        prefix=prefix,
        exclude_code=code,
        game=game,
        status=CodeStatus.OK,
    )
    return len(existing_codes) > 0


async def verify_code_status(  # ruff: ignore[too-many-return-statements,too-many-branches]
    cookies: str | None, code: str, game: Game
) -> tuple[CodeStatus, bool]:
    if game is Game.hyg:
        return await verify_hyg_code_status(cookies, code)

    if not supports_web_verification(game):
        logger.info(f"Game {game.value!r} does not support web verification; marking code as OK.")
        return CodeStatus.OK, False

    if not cookies:
        logger.info(f"No cookies available for {game.value!r}; assuming code is valid.")
        return CodeStatus.OK, False

    gpy_game = GAME_TO_GENSHIN_GAME[game]
    game_uids = await get_game_uids()
    uid = game_uids.get(game.value)
    if uid is None:
        logger.info(f"Game {game.value!r} does not have a UID configured; assuming code is valid.")
        return CodeStatus.OK, False

    client = genshin.Client(cookies)

    try:
        await client.redeem_code(code, game=gpy_game, uid=uid)
    except genshin.RedemptionClaimed:
        exists = await same_family_code_exists(code, game)
        if exists:
            return CodeStatus.NOT_OK, True
        return CodeStatus.OK, True
    except genshin.RedemptionCooldown:
        await asyncio.sleep(60)
        return await verify_code_status(cookies, code, game)
    except genshin.RedemptionException:
        return CodeStatus.NOT_OK, True
    except genshin.InvalidCookies:
        try:
            new_cookies = await genshin.fetch_cookie_with_stoken_v2(cookies, token_types=[2, 4])
        except genshin.GenshinException as refresh_err:
            logger.warning(
                f"Cookies for {game.value!r} lack valid cookie_token/stoken_v2 ({refresh_err}); "
                "assuming code is valid without web redemption."
            )
            return CodeStatus.OK, False

        dict_cookies = genshin.parse_cookie(cookies)
        dict_cookies.update(new_cookies)

        str_cookies = "; ".join(f"{key}={value}" for key, value in dict_cookies.items())
        await set_cookies(game, str_cookies)
        logger.info(f"Updated cookies for {game.value!r}")

        return await verify_code_status(str_cookies, code, game)
    except genshin.GenshinException as e:
        if e.retcode == -2024:  # Code cannot be redeemed on web
            return CodeStatus.NOT_OK, True
        raise
    else:
        exists = await same_family_code_exists(code, game)
        if exists:
            return CodeStatus.NOT_OK, True
        return CodeStatus.OK, True
