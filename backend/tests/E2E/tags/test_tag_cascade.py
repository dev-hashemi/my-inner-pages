import pytest
from httpx import AsyncClient

from app.journals.db.models import Journal
from app.journals.db.tag_model import Tag
from tests.config import TAGS_PREFIX


@pytest.mark.asyncio
@pytest.mark.parametrize("method, expected", [("PUT", "#rest"), ("DELETE", "pause")])
async def test_legacy_inline_hashtag_is_updated_only_for_its_owner(
    authenticated_client: AsyncClient, test_user: dict, method: str, expected: str
) -> None:
    owner = test_user["user_id"]
    await Tag(user_id=owner, name="pause").insert()
    # Pre-Tiptap entries can have plain text without an AST or an explicit tag.
    journals = Journal.get_motor_collection()
    original = "Try #PAUSE then #pauseworthy."
    stored = await journals.insert_many([
        {"user_id": user, "content_text": original} for user in (owner, "another-owner")
    ])

    kwargs = {"json": {"new_name": "rest"}} if method == "PUT" else {}
    response = await authenticated_client.request(method, f"{TAGS_PREFIX}/pause", **kwargs)

    assert response.status_code == 200
    updated = await journals.find_one({"_id": stored.inserted_ids[0]})
    assert updated["content_text"] == f"Try {expected} then #pauseworthy."
    assert updated["word_count"] == 4
    other = await journals.find_one({"_id": stored.inserted_ids[1]})
    assert other["content_text"] == original
