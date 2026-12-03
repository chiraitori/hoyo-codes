from __future__ import annotations

import asyncio
from typing import Final

import genshin
from loguru import logger

from api.database import CodeStatus, Game
from api.repository import RedeemCodeRepository
from api.utils import get_game_uids, set_cookies

GAME_TO_GENSHIN_GAME: Final[dict[Game, genshin.Game]] = {
    Game.genshin: genshin.Game.GENSHIN,
    Game.honkai3rd: genshin.Game.HONKAI,
    Game.hkrpg: genshin.Game.STARRAIL,
    Game.nap: genshin.Game.ZZZ,
    Game.tot: genshin.Game.TOT,
}

# Games whose codes are redeemed in-game only or unsupported by genshin.py web redemption.
IN_GAME_ONLY_GAMES: Final[frozenset[Game]] = frozenset({Game.hyg, Game.honkai3rd, Game.tot})


def supports_web_verification(game: Game) -> bool:
    return game in GAME_TO_GENSHIN_GAME and game not in IN_GAME_ONLY_GAMES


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


async def verify_code_status(  # ruff: ignore[too-many-return-statements]
    cookies: str | None, code: str, game: Game
) -> tuple[CodeStatus, bool]:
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
        new_cookies = await genshin.fetch_cookie_with_stoken_v2(cookies, token_types=[2, 4])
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
