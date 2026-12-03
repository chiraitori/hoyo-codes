from __future__ import annotations

from pydantic import BaseModel, field_validator

from .database import CodeStatus, Game


class CreateCode(BaseModel):
    code: str
    game: Game
    rewards: str = ""
    status: CodeStatus | None = None
    expires_at: int | None = None
    skip_verify: bool = False

    @field_validator("code")
    @classmethod
    def __normalize_code(cls, v: str) -> str:
        normalized = v.strip().upper()
        if not normalized:
            msg = "Code cannot be empty"
            raise ValueError(msg)
        return normalized


class UpdateCode(BaseModel):
    status: CodeStatus | None = None
    rewards: str | None = None
    expires_at: int | None = None
