from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from loguru import logger
from pydantic import BaseModel, Field
from pymongo import ASCENDING, AsyncMongoClient

from .config import settings

if TYPE_CHECKING:
    from pymongo.asynchronous.collection import AsyncCollection
    from pymongo.asynchronous.database import AsyncDatabase


class CodeStatus(StrEnum):
    OK = "OK"
    NOT_OK = "NOT_OK"


class Game(StrEnum):
    # Genshin Impact
    genshin = "genshin"
    # Honkai: Star Rail
    hkrpg = "hkrpg"
    # Honkai Impact 3rd
    honkai3rd = "honkai3rd"
    # Zenless Zone Zero
    nap = "nap"
    # Tears of Themis
    tot = "tot"
    # Petit Planet (HoYoPlay biz: hyg_global)
    hyg = "hyg"


class RedeemCode(BaseModel):
    id: int
    code: str
    status: CodeStatus
    game: Game
    rewards: str = ""
    expires_at: int | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def to_api_dict(self) -> dict[str, Any]:
        """Serialize to the public JSON shape expected by hoyo-codes clients."""
        payload: dict[str, Any] = {
            "id": self.id,
            "code": self.code,
            "status": self.status.value,
            "game": self.game.value,
            "rewards": self.rewards,
        }
        if self.expires_at:
            payload["offline_at"] = self.expires_at
        return payload


class Database:
    client: AsyncMongoClient[dict[str, Any]] | None = None
    database: AsyncDatabase[dict[str, Any]] | None = None

    @classmethod
    async def connect(
        cls,
        uri: str | None = None,
        db_name: str | None = None,
    ) -> None:
        """Connect to MongoDB and ensure collection indexes exist."""
        if cls.client is not None and cls.database is not None:
            return

        target_uri = uri or settings.mongodb_uri
        target_db = db_name or settings.mongodb_db_name

        client: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(
            target_uri,
            serverSelectionTimeoutMS=10_000,
        )
        database = client[target_db]

        # Ensure required indexes on startup.
        codes = database["redeem_codes"]
        await codes.create_index([("code", ASCENDING), ("game", ASCENDING)], unique=True)
        await codes.create_index([("id", ASCENDING)], unique=True)
        await codes.create_index([("game", ASCENDING), ("status", ASCENDING), ("id", ASCENDING)])

        cls.client = client
        cls.database = database
        logger.info(f"Connected to MongoDB database {target_db!r}")

    @classmethod
    async def ensure_connected(cls) -> None:
        if cls.database is None:
            await cls.connect()

    @classmethod
    async def disconnect(cls) -> None:
        if cls.client is not None:
            await cls.client.close()
            cls.client = None
            cls.database = None
            logger.info("Disconnected from MongoDB")

    @classmethod
    def get_collection(cls, collection_name: str) -> AsyncCollection[dict[str, Any]]:
        if cls.database is None:
            msg = "MongoDB is not connected. Call Database.connect() first."
            raise RuntimeError(msg)
        return cls.database[collection_name]

    @classmethod
    def get_codes_collection(cls) -> AsyncCollection[dict[str, Any]]:
        return cls.get_collection("redeem_codes")

    @classmethod
    def get_counters_collection(cls) -> AsyncCollection[dict[str, Any]]:
        return cls.get_collection("counters")
