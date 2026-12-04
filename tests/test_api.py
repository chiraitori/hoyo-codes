from __future__ import annotations

import copy
import re
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from pymongo import ASCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

from api.app import app
from api.codes.parsers import parse_game8, parse_hoyolab, parse_pcgamer
from api.codes.sources import CODE_URLS, CodeSource
from api.codes.status_verifier import supports_web_verification, verify_code_status
from api.codes.task import check_codes, save_codes
from api.config import settings
from api.database import CodeStatus, Database, Game
from api.repository import RedeemCodeRepository


def _matches_filter(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    for key, condition in query.items():
        value = doc.get(key)
        if isinstance(condition, dict):
            for op, expected in condition.items():
                if op == "$ne" and value == expected:
                    return False
                if op == "$regex" and (not isinstance(value, str) or re.search(expected, value) is None):
                    return False
                if op == "$gt" and (value is None or value <= expected):
                    return False
                if op == "$lte" and (value is None or value > expected):
                    return False
        elif value != condition:
            return False
    return True


class FakeAsyncCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = [copy.deepcopy(doc) for doc in docs]

    def sort(self, field: str, direction: int = ASCENDING) -> FakeAsyncCursor:
        self._docs.sort(key=lambda doc: doc.get(field, 0), reverse=direction < 0)
        return self

    async def to_list(self, length: int | None = None) -> list[dict[str, Any]]:
        if length is None:
            return list(self._docs)
        return list(self._docs[:length])


class FakeAsyncCollection:
    def __init__(self, *, enforce_unique_codes: bool = False) -> None:
        self.docs: list[dict[str, Any]] = []
        self._enforce_unique_codes = enforce_unique_codes

    async def insert_one(self, doc: dict[str, Any]) -> SimpleNamespace:
        if self._enforce_unique_codes:
            for existing in self.docs:
                if existing["id"] == doc["id"] or (
                    existing["code"] == doc["code"] and existing["game"] == doc["game"]
                ):
                    msg = "duplicate key error"
                    raise DuplicateKeyError(msg)
        self.docs.append(copy.deepcopy(doc))
        return SimpleNamespace(inserted_id=doc.get("_id", doc.get("id")))

    async def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs:
            if _matches_filter(doc, query):
                return copy.deepcopy(doc)
        return None

    def find(self, query: dict[str, Any]) -> FakeAsyncCursor:
        matched = [doc for doc in self.docs if _matches_filter(doc, query)]
        return FakeAsyncCursor(matched)

    async def find_one_and_update(
        self,
        query: dict[str, Any],
        update: dict[str, Any],
        *,
        upsert: bool = False,
        return_document: bool = ReturnDocument.BEFORE,
    ) -> dict[str, Any] | None:
        target: dict[str, Any] | None = None
        for doc in self.docs:
            if _matches_filter(doc, query):
                target = doc
                break

        if target is None:
            if not upsert:
                return None
            target = copy.deepcopy(query)
            self.docs.append(target)

        before = copy.deepcopy(target)
        for key, inc_val in update.get("$inc", {}).items():
            target[key] = target.get(key, 0) + inc_val
        for key, set_val in update.get("$set", {}).items():
            target[key] = set_val

        return copy.deepcopy(target) if return_document == ReturnDocument.AFTER else before

    async def delete_one(self, query: dict[str, Any]) -> SimpleNamespace:
        for index, doc in enumerate(self.docs):
            if _matches_filter(doc, query):
                del self.docs[index]
                return SimpleNamespace(deleted_count=1)
        return SimpleNamespace(deleted_count=0)

    async def update_many(self, query: dict[str, Any], update: dict[str, Any]) -> SimpleNamespace:
        modified = 0
        for doc in self.docs:
            if _matches_filter(doc, query):
                for key, set_val in update.get("$set", {}).items():
                    doc[key] = set_val
                modified += 1
        return SimpleNamespace(modified_count=modified)


@pytest.fixture
def fake_mongo(monkeypatch: pytest.MonkeyPatch) -> dict[str, FakeAsyncCollection]:
    collections = {
        "redeem_codes": FakeAsyncCollection(enforce_unique_codes=True),
        "counters": FakeAsyncCollection(),
    }
    monkeypatch.setattr(Database, "database", collections)
    monkeypatch.setattr(Database, "client", object())
    monkeypatch.setattr(settings, "api_token", "test-secret-token")
    return collections


def test_petit_planet_source_and_web_verification_flags() -> None:
    assert Game.hyg in CODE_URLS
    assert CodeSource.HOYOLAB in CODE_URLS[Game.hyg]
    assert "game_id=10" in CODE_URLS[Game.hyg][CodeSource.HOYOLAB]

    assert supports_web_verification(Game.genshin) is True
    assert supports_web_verification(Game.hkrpg) is True
    assert supports_web_verification(Game.nap) is True
    assert supports_web_verification(Game.hyg) is False
    assert supports_web_verification(Game.honkai3rd) is False
    assert supports_web_verification(Game.tot) is False


def test_parse_hoyolab_handles_codes_and_sparse_payloads() -> None:
    payload = {
        "retcode": 0,
        "data": {
            "modules": [
                {"exchange_group": None},
                {"other_module": {}},
                {
                    "exchange_group": {
                        "bonuses": [
                            {"exchange_code": " ptpl1204 "},
                            {"exchange_code": "SECOND999/extra"},
                            {"exchange_code": ""},
                        ]
                    }
                },
            ]
        },
    }
    assert parse_hoyolab(payload) == [("PTPL1204", ""), ("SECOND999", "")]
    assert parse_hoyolab({"retcode": 0, "data": {"modules": []}}) == []
    assert parse_hoyolab({"retcode": 0, "data": None}) == []


async def test_repository_crud_autoincrement_family_and_expiry(
    fake_mongo: dict[str, FakeAsyncCollection],
) -> None:
    assert "redeem_codes" in fake_mongo

    first = await RedeemCodeRepository.create(
        code="ptpl1204",
        game=Game.hyg,
        status=CodeStatus.OK,
        rewards="Curio Sea Whistle x10",
        expires_at=1_798_941_600,
    )
    second = await RedeemCodeRepository.create(
        code="ZZZ25ALPHA",
        game=Game.nap,
        status=CodeStatus.OK,
    )
    third = await RedeemCodeRepository.create(
        code="ZZZ25BETA",
        game=Game.nap,
        status=CodeStatus.OK,
    )

    assert [first.id, second.id, third.id] == [1, 2, 3]
    assert first.code == "PTPL1204"
    assert first.to_api_dict()["offline_at"] == 1_798_941_600

    same_family = await RedeemCodeRepository.find_same_family_codes(
        prefix="ZZZ25",
        exclude_code="ZZZ25BETA",
        game=Game.nap,
    )
    assert [row.code for row in same_family] == ["ZZZ25ALPHA"]

    updated = await RedeemCodeRepository.update_by_id(first.id, expires_at=1_700_000_000)
    assert updated is not None
    assert updated.expires_at == 1_700_000_000

    expired_count = await RedeemCodeRepository.expire_past_due_codes(now_ts=1_700_000_001)
    assert expired_count == 1
    refreshed = await RedeemCodeRepository.find_by_id(first.id)
    assert refreshed is not None
    assert refreshed.status is CodeStatus.NOT_OK

    assert await RedeemCodeRepository.delete_by_id(third.id) is True
    assert await RedeemCodeRepository.delete_by_id(9999) is False


async def test_verify_and_save_hyg_codes_without_cookies(
    fake_mongo: dict[str, FakeAsyncCollection],
) -> None:
    assert fake_mongo["redeem_codes"].docs == []

    status, redeemed = await verify_code_status(None, "PTPL1204", Game.hyg)
    assert status is CodeStatus.OK
    assert redeemed is False

    new_codes = await save_codes([("PTPL1204", ""), ("PTPL1204", "Curio Sea Whistle x10")], Game.hyg)
    assert new_codes == ["PTPL1204"]

    saved = await RedeemCodeRepository.find_first("PTPL1204", Game.hyg)
    assert saved is not None
    assert saved.status is CodeStatus.OK
    assert saved.rewards == "Curio Sea Whistle x10"


async def test_check_codes_expires_timed_hyg_codes(
    fake_mongo: dict[str, FakeAsyncCollection],
) -> None:
    assert fake_mongo["redeem_codes"].docs == []

    expired = await RedeemCodeRepository.create(
        code="OLDHYG01",
        game=Game.hyg,
        status=CodeStatus.OK,
        expires_at=1_000_000_000,
    )
    active = await RedeemCodeRepository.create(
        code="PTPL1204",
        game=Game.hyg,
        status=CodeStatus.OK,
        expires_at=4_000_000_000,
    )

    await check_codes()

    expired_after = await RedeemCodeRepository.find_by_id(expired.id)
    active_after = await RedeemCodeRepository.find_by_id(active.id)
    assert expired_after is not None
    assert expired_after.status is CodeStatus.NOT_OK
    assert active_after is not None
    assert active_after.status is CodeStatus.OK


async def test_fastapi_endpoints_with_mongodb_and_hyg(
    fake_mongo: dict[str, FakeAsyncCollection],
) -> None:
    assert fake_mongo["redeem_codes"].docs == []
    auth_headers = {"Authorization": "Bearer test-secret-token"}

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        health_resp = await client.get("/health")
        assert health_resp.status_code == 200
        assert health_resp.json() == {"status": "ok", "database": "mongodb"}

        games_resp = await client.get("/games")
        assert games_resp.status_code == 200
        assert "hyg" in games_resp.json()["games"]

        unauth_resp = await client.post("/codes", json={"code": "PTPL1204", "game": "hyg"})
        assert unauth_resp.status_code == 401

        create_resp = await client.post(
            "/codes",
            headers=auth_headers,
            json={
                "code": "ptpl1204",
                "game": "hyg",
                "rewards": "Curio Sea Whistle x10",
                "expires_at": 1_798_941_600,
            },
        )
        assert create_resp.status_code == 201
        created = create_resp.json()
        assert created == {
            "id": 1,
            "code": "PTPL1204",
            "status": "OK",
            "game": "hyg",
            "rewards": "Curio Sea Whistle x10",
            "offline_at": 1_798_941_600,
        }

        dup_resp = await client.post(
            "/codes",
            headers=auth_headers,
            json={"code": "PTPL1204", "game": "hyg"},
        )
        assert dup_resp.status_code == 400

        list_resp = await client.get("/codes", params={"game": "hyg"})
        assert list_resp.status_code == 200
        assert list_resp.json() == {"codes": [created], "game": "hyg"}

        check_resp = await client.post(
            "/check-code",
            headers=auth_headers,
            params={"code": "PTPL1204", "game": "hyg"},
        )
        assert check_resp.status_code == 200
        assert check_resp.json() == {"status": "OK", "redeemed": False}

        patch_resp = await client.patch(
            "/codes/1",
            headers=auth_headers,
            json={"rewards": "Curio Sea Whistle x10, Starlight x100", "expires_at": None},
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json() == {
            "id": 1,
            "code": "PTPL1204",
            "status": "OK",
            "game": "hyg",
            "rewards": "Curio Sea Whistle x10, Starlight x100",
        }

        delete_resp = await client.delete("/codes/1", headers=auth_headers)
        assert delete_resp.status_code == 204

        empty_resp = await client.get("/codes", params={"game": "hyg"})
        assert empty_resp.status_code == 200
        assert empty_resp.json() == {"codes": [], "game": "hyg"}


def test_parse_pcgamer_and_game8_for_petit_planet() -> None:
    assert CodeSource.PCGAMER in CODE_URLS[Game.hyg]
    assert CodeSource.GAME8 in CODE_URLS[Game.hyg]

    pcgamer_html = """
    <h2>Active Petit Planet codes</h2>
    <table>
      <thead><tr><th><p>Code</p></th><th><p>Reward</p></th></tr></thead>
      <tbody>
        <tr><td><p>PTPL1204 </p></td><td><p>10 Curio Sea Whistle</p></td></tr>
        <tr><td><p>CUPTPL1204</p></td><td><p>100 Dough, 1 Quartz, 10 Stone</p></td></tr>
      </tbody>
    </table>
    <h2>Expired codes</h2>
    <table>
      <thead><tr><th>Code</th><th>Reward</th></tr></thead>
      <tbody><tr><td>OLDEXPIRED</td><td>50 Dough</td></tr></tbody>
    </table>
    """
    assert parse_pcgamer(pcgamer_html) == [
        ("PTPL1204", "10 Curio Sea Whistle"),
        ("CUPTPL1204", "100 Dough, 1 Quartz, 10 Stone"),
    ]

    game8_html = """
    <h3>All Active Redeem Codes</h3>
    <table class="a-table">
      <tr><th>Redeem Codes</th><th>Rewards</th></tr>
      <tr>
        <td><input class="a-clipboard__textInput" value="CUPTPL1204" readonly></td>
        <td><div class="align">Quartz x1</div><div class="align">Stone x10</div><div class="align">Dough x100</div></td>
      </tr>
    </table>
    """
    assert parse_game8(game8_html) == [
        ("CUPTPL1204", "Quartz x1, Stone x10, Dough x100"),
    ]
