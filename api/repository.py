from __future__ import annotations

import re
import time
from datetime import UTC, datetime
from typing import Any

from pymongo import ASCENDING, ReturnDocument

from .database import CodeStatus, Database, Game, RedeemCode

_UNSET: Any = object()


def _doc_to_model(doc: dict[str, Any]) -> RedeemCode:
    return RedeemCode(
        id=int(doc["id"]),
        code=str(doc["code"]),
        status=CodeStatus(doc["status"]),
        game=Game(doc["game"]),
        rewards=str(doc.get("rewards") or ""),
        expires_at=doc.get("expires_at"),
        created_at=doc.get("created_at") or datetime.now(UTC),
    )


class RedeemCodeRepository:
    @staticmethod
    async def _next_id() -> int:
        counters = Database.get_counters_collection()
        counter = await counters.find_one_and_update(
            {"_id": "redeem_codes"},
            {"$inc": {"seq": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        if counter is None:
            msg = "Failed to generate next redeem code id"
            raise RuntimeError(msg)
        return int(counter["seq"])

    @staticmethod
    async def create(
        code: str,
        game: Game,
        status: CodeStatus,
        rewards: str = "",
        expires_at: int | None = None,
    ) -> RedeemCode:
        codes = Database.get_codes_collection()
        code_id = await RedeemCodeRepository._next_id()
        now = datetime.now(UTC)

        doc: dict[str, Any] = {
            "id": code_id,
            "code": code.strip().upper(),
            "game": game.value,
            "status": status.value,
            "rewards": rewards or "",
            "expires_at": expires_at,
            "created_at": now,
        }
        await codes.insert_one(doc)
        return _doc_to_model(doc)

    @staticmethod
    async def find_first(code: str, game: Game) -> RedeemCode | None:
        codes = Database.get_codes_collection()
        doc = await codes.find_one({"code": code.strip().upper(), "game": game.value})
        return _doc_to_model(doc) if doc is not None else None

    @staticmethod
    async def find_by_id(code_id: int) -> RedeemCode | None:
        codes = Database.get_codes_collection()
        doc = await codes.find_one({"id": code_id})
        return _doc_to_model(doc) if doc is not None else None

    @staticmethod
    async def find_many(
        *,
        game: Game | None = None,
        status: CodeStatus | None = None,
    ) -> list[RedeemCode]:
        codes = Database.get_codes_collection()
        query: dict[str, Any] = {}
        if game is not None:
            query["game"] = game.value
        if status is not None:
            query["status"] = status.value

        cursor = codes.find(query).sort("id", ASCENDING)
        docs = await cursor.to_list(length=None)
        return [_doc_to_model(doc) for doc in docs]

    @staticmethod
    async def find_same_family_codes(
        prefix: str,
        exclude_code: str,
        game: Game,
        status: CodeStatus = CodeStatus.OK,
    ) -> list[RedeemCode]:
        codes = Database.get_codes_collection()
        cursor = codes.find(
            {
                "game": game.value,
                "status": status.value,
                "code": {
                    "$regex": f"^{re.escape(prefix)}",
                    "$ne": exclude_code,
                },
            }
        )
        docs = await cursor.to_list(length=None)
        return [_doc_to_model(doc) for doc in docs]

    @staticmethod
    async def update_by_id(
        code_id: int,
        *,
        status: CodeStatus | None = None,
        rewards: str | None = None,
        expires_at: int | None = _UNSET,
    ) -> RedeemCode | None:
        updates: dict[str, Any] = {}
        if status is not None:
            updates["status"] = status.value
        if rewards is not None:
            updates["rewards"] = rewards
        if expires_at is not _UNSET:
            updates["expires_at"] = expires_at

        if not updates:
            return await RedeemCodeRepository.find_by_id(code_id)

        codes = Database.get_codes_collection()
        doc = await codes.find_one_and_update(
            {"id": code_id},
            {"$set": updates},
            return_document=ReturnDocument.AFTER,
        )
        return _doc_to_model(doc) if doc is not None else None

    @staticmethod
    async def delete_by_id(code_id: int) -> bool:
        codes = Database.get_codes_collection()
        result = await codes.delete_one({"id": code_id})
        return result.deleted_count > 0

    @staticmethod
    async def expire_past_due_codes(now_ts: int | None = None) -> int:
        current = int(time.time()) if now_ts is None else now_ts
        codes = Database.get_codes_collection()
        result = await codes.update_many(
            {
                "status": CodeStatus.OK.value,
                "expires_at": {"$gt": 0, "$lte": current},
            },
            {"$set": {"status": CodeStatus.NOT_OK.value}},
        )
        return int(result.modified_count)
