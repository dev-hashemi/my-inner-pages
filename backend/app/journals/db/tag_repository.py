import re
from datetime import datetime, timezone
from typing import Optional

from pymongo import UpdateOne

from app.core.logging import get_logger
from app.core.repository import repository_errors
from app.journals.db.models import Journal
from app.journals.db.tag_model import Tag
from app.journals.utils.tiptap_parser import (
    extract_text_from_tiptap_json,
    replace_hashtag_in_text,
    replace_hashtag_in_tiptap_json,
)

logger = get_logger(__name__)


class TagRepository:
    def __init__(self):
        self.model = Tag

    async def upsert_tags(self, user_id: str, tags: list[str]) -> None:
        if not tags:
            return
        with repository_errors(logger, "tag_upsert_failed", "upsert tags", user_id=user_id):
            now = datetime.now(timezone.utc)
            ops = [
                UpdateOne(
                    {"user_id": user_id, "name": name},
                    {
                        "$inc": {"usage_count": 1},
                        "$setOnInsert": {"color": None, "created_at": now},
                    },
                    upsert=True,
                )
                for name in tags
            ]
            await self.model.get_motor_collection().bulk_write(ops, ordered=False)

    async def remove_tags(self, user_id: str, tags: list[str]) -> None:
        if not tags:
            return
        with repository_errors(logger, "tag_remove_failed", "remove tags", user_id=user_id):
            collection = self.model.get_motor_collection()
            ops = [
                UpdateOne(
                    {"user_id": user_id, "name": name},
                    {"$inc": {"usage_count": -1}},
                )
                for name in tags
            ]
            await collection.bulk_write(ops, ordered=False)
            await collection.delete_many(
                {"user_id": user_id, "name": {"$in": tags}, "usage_count": {"$lte": 0}}
            )

    async def replace_tags(
        self, user_id: str, old_tags: list[str], new_tags: list[str]
    ) -> None:
        old_set = set(old_tags)
        new_set = set(new_tags)

        removed = list(old_set - new_set)
        added = list(new_set - old_set)

        if removed:
            await self.remove_tags(user_id, removed)
        if added:
            await self.upsert_tags(user_id, added)

    async def list_tags(
        self,
        user_id: str,
        query: Optional[str] = None,
        limit: int = 50,
    ) -> list[Tag]:
        with repository_errors(logger, "tag_list_failed", "list tags", user_id=user_id):
            filter_dict: dict = {"user_id": user_id}
            if query:
                escaped = re.escape(query)
                filter_dict["name"] = {"$regex": f"^{escaped}", "$options": "i"}
            return await (
                self.model.find(filter_dict)
                .sort("name")
                .limit(limit)
                .to_list()
            )

    async def get_all_tags(self, user_id: str) -> list[Tag]:
        with repository_errors(logger, "tag_get_all_failed", "get all tags", user_id=user_id):
            return await (
                self.model.find({"user_id": user_id})
                .sort("name")
                .to_list()
            )

    async def rename_tag(self, user_id: str, old_name: str, new_name: str) -> None:
        old_norm = old_name.strip().lower()
        new_norm = new_name.strip().lower()
        if not old_norm or not new_norm:
            raise ValueError("Tag names cannot be empty")
        if old_norm == new_norm:
            return

        with repository_errors(logger, "tag_rename_failed", "rename tag", user_id=user_id):
            tag_doc = await self.model.find_one(
                {"user_id": user_id, "name": old_norm}
            )
            if not tag_doc:
                raise ValueError(f"Tag '{old_name}' not found")

            target = await self.model.find_one(
                {"user_id": user_id, "name": new_norm}
            )
            if target:
                target.usage_count += tag_doc.usage_count
                if tag_doc.color and not target.color:
                    target.color = tag_doc.color
                await target.save()
                await tag_doc.delete()
            else:
                tag_doc.name = new_norm
                await tag_doc.save()

            await self._update_journal_tags(user_id, old_norm, new_norm)

    async def update_tag(
        self, user_id: str, name: str, color: Optional[str] = None,
    ) -> Optional[Tag]:
        with repository_errors(logger, "tag_update_failed", "update tag", user_id=user_id):
            normalized = name.strip().lower()
            tag = await self.model.find_one({"user_id": user_id, "name": normalized})
            if not tag:
                return None
            if color is not None:
                tag.color = color
            await tag.save()
            return tag

    async def delete_tag(self, user_id: str, name: str) -> None:
        norm = name.strip().lower()
        if not norm:
            return
        with repository_errors(logger, "tag_delete_failed", "delete tag", user_id=user_id):
            tag_doc = await self.model.find_one(
                {"user_id": user_id, "name": norm}
            )
            if tag_doc:
                await tag_doc.delete()

            await self._update_journal_tags(user_id, norm, None)

    async def _update_journal_tags(
        self, user_id: str, old_name: str, new_name: Optional[str]
    ) -> None:
        """Apply a rename or removal to tag lists, rich text and legacy plain text."""
        hashtag = re.compile(rf"#{re.escape(old_name)}\b", re.IGNORECASE)
        journals = await Journal.find({
            "user_id": user_id,
            "$or": [
                {"tags": old_name},
                {"content_text": {"$regex": hashtag.pattern, "$options": "i"}},
            ],
        }).to_list()

        for journal in journals:
            has_tag = old_name in journal.tags
            if has_tag:
                if new_name is None:
                    journal.tags = [tag for tag in journal.tags if tag != old_name]
                else:
                    renamed = [new_name if tag == old_name else tag for tag in journal.tags]
                    journal.tags = list(dict.fromkeys(renamed))

            content_text = None
            if journal.content_json and hashtag.search(extract_text_from_tiptap_json(journal.content_json)):
                journal.content_json = replace_hashtag_in_tiptap_json(journal.content_json, old_name, new_name)
                content_text = extract_text_from_tiptap_json(journal.content_json)
            elif journal.content_text and hashtag.search(journal.content_text):
                content_text = replace_hashtag_in_text(journal.content_text, old_name, new_name)

            if content_text is not None:
                journal.content_text = content_text
                journal.word_count = len(content_text.split())
            if has_tag or content_text is not None:
                await journal.save()
