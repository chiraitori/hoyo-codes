from __future__ import annotations

import asyncio

import aiohttp
import orjson
from loguru import logger
from pymongo.errors import DuplicateKeyError

from ..codes.status_verifier import supports_web_verification, verify_code_status
from ..config import settings
from ..database import CodeStatus, Database, Game
from ..repository import RedeemCodeRepository
from ..utils import get_cookies, send_alert, send_new_codes
from . import parsers
from .sources import CODE_URLS, CodeSource

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36"
PROXY_URL = settings.proxy_url


async def fetch_content(session: aiohttp.ClientSession, url: str) -> str:
    async with session.get(url, headers={"x-rpc-client_type": "4"}) as resp:
        logger.info(f"Fetching content from {url}")
        resp.raise_for_status()
        return await resp.text()


async def save_codes(codes: list[tuple[str, str]], game: Game) -> list[str]:
    new_codes: list[str] = []
    needs_web_verify = supports_web_verification(game)
    cookies = await get_cookies(game) if (needs_web_verify or game is Game.hyg) else None

    if needs_web_verify and cookies is None:
        logger.warning(f"No cookies found for {game.value!r}, skipping code verification")
        return []

    for code, rewards in codes:
        existing_row = await RedeemCodeRepository.find_first(code, game)
        if existing_row is not None:
            if not existing_row.rewards and rewards:
                await RedeemCodeRepository.update_by_id(existing_row.id, rewards=rewards)
                logger.info(f"Updated rewards for code {(code, rewards)} for {game.value!r}")
            continue

        status, redeemed = await verify_code_status(cookies, code, game)
        try:
            await RedeemCodeRepository.create(
                code=code,
                game=game,
                status=status,
                rewards=rewards,
            )
        except DuplicateKeyError:
            continue

        if status is CodeStatus.OK:
            new_codes.append(code)
        logger.info(f"Saved code {(code, rewards)} for {game.value!r} with status {status}")

        if redeemed:
            await asyncio.sleep(10)

    return new_codes


async def fetch_codes_task(  # ruff: ignore[too-many-branches]
    session: aiohttp.ClientSession, url: str, source: CodeSource, game: Game
) -> list[tuple[str, str]] | None:
    try:
        content = await fetch_content(session, url)
    except Exception as e:
        logger.error(f"Failed to fetch content from {url}: {e}")
        return None

    try:
        codes = None
        match source:
            case CodeSource.GAMESRADAR:
                codes = parsers.parse_gamesradar(content)
            case CodeSource.POCKETTACTICS:
                codes = parsers.parse_pockettactics(content)
            case CodeSource.PRYDWEN:
                codes = parsers.parse_prydwen(content)
            case CodeSource.GAMERANT:
                codes = parsers.parse_gamerant(content)
            case CodeSource.TRYHARD_GUIDES:
                codes = parsers.parse_tryhard_guides(content)
            case CodeSource.HSR_FANDOM:
                codes = parsers.parse_hsr_fandom(orjson.loads(content))
            case CodeSource.GI_FANDOM:
                codes = parsers.parse_gi_fandom(orjson.loads(content))
            case CodeSource.ZZZ_FANDOM:
                codes = parsers.parse_zzz_fandom(orjson.loads(content))
            case CodeSource.HOYOLAB:
                codes = parsers.parse_hoyolab(orjson.loads(content))
            case CodeSource.PCGAMER:
                codes = parsers.parse_pcgamer(content)
            case CodeSource.GAME8:
                codes = parsers.parse_game8(content)
            case _:
                logger.error(f"Unknown code source {source!r}")

        if codes is not None:
            return [(parsers.sanitize_code(code), rewards) for code, rewards in codes]
    except Exception:
        logger.exception(f"Failed to parse codes from {source!r} for {game.value!r}")
        return None

    return None


async def fetch_codes() -> dict[Game, list[tuple[str, str]]]:
    result: dict[Game, list[tuple[str, str]]] = {}
    headers = {"User-Agent": USER_AGENT}

    async with aiohttp.ClientSession(headers=headers, proxy=settings.proxy_url) as session:
        for game, code_sources in CODE_URLS.items():
            game_codes: list[tuple[str, str]] = []

            for source, url in code_sources.items():
                codes = await fetch_codes_task(session, url, source, game)
                if codes is None:
                    continue

                if not codes and source not in {
                    CodeSource.HOYOLAB,  # Hoyolab API only has codes during livestreams
                    CodeSource.GI_FANDOM,  # Network issues or web crawler got blocked
                    CodeSource.HSR_FANDOM,
                    CodeSource.ZZZ_FANDOM,
                }:
                    msg = (
                        f"No codes found from {source!r} for {game.value!r}, "
                        "the parser may be outdated"
                    )
                    logger.warning(msg)
                    await send_alert(msg)
                    continue

                game_codes.extend(codes)

            deduped: dict[str, str] = {}
            for code, rewards in game_codes:
                existing_rewards = deduped.get(code, "")
                if code not in deduped or (not existing_rewards and rewards):
                    deduped[code] = rewards
            result[game] = list(deduped.items())

    return result


async def update_codes() -> None:
    logger.info("Update codes task started")

    opened_connection = Database.database is None
    await Database.ensure_connected()

    try:
        logger.info("Fetching codes")
        game_codes = await fetch_codes()
        for game, codes in game_codes.items():
            try:
                new_codes = await save_codes(codes, game)
                await send_new_codes(new_codes, game=game)
            except Exception:
                logger.exception(f"Failed to save or notify codes for {game.value!r}")
    finally:
        if opened_connection:
            await Database.disconnect()
        logger.info("Done")


async def check_codes() -> None:
    logger.info("Check codes task started")

    opened_connection = Database.database is None
    await Database.ensure_connected()

    try:
        expired_count = await RedeemCodeRepository.expire_past_due_codes()
        if expired_count > 0:
            logger.info(f"Marked {expired_count} past-due timed code(s) as NOT_OK")

        codes = await RedeemCodeRepository.find_many(status=CodeStatus.OK)
        for code in codes:
            if not supports_web_verification(code.game):
                continue

            cookies = await get_cookies(code.game)
            if cookies is None:
                logger.warning(
                    f"No cookies found for {code.game.value!r}, skipping code verification"
                )
                continue

            logger.info(f"Checking status of code {code.code!r}, game {code.game.value!r}")

            status, redeemed = await verify_code_status(cookies, code.code, code.game)
            if status != code.status:
                await RedeemCodeRepository.update_by_id(code.id, status=status)
                logger.info(f"Updated status of code {code.code} to {status}")

            if redeemed:
                await asyncio.sleep(10)
    finally:
        if opened_connection:
            await Database.disconnect()
        logger.info("Done")
