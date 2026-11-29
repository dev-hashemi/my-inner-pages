import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from beanie import PydanticObjectId
from beanie.odm.queries.update import UpdateResponse
from pymongo.errors import PyMongoError, DuplicateKeyError

from app.auth.db.models import User
from app.core.exceptions import RepositoryException, DuplicateDocumentException
from app.core.logging import get_logger
from app.core.repository import repository_errors

logger = get_logger(__name__)


class UserRepository:
    """Repository for user data access operations."""

    model = User

    async def create(
        self,
        email: str,
        hashed_password: Optional[str] = None,
        google_id: Optional[str] = None,
        is_verified: bool = False,
    ) -> User:
        try:
            user = User(
                email=email.lower(),
                hashed_password=hashed_password,
                google_id=google_id,
                is_verified=is_verified,
            )
            await user.insert()
            logger.info("user_created", user_id=str(user.id), email=email)
            return user
        except DuplicateKeyError:
            logger.warning("user_duplicate_email", email=email)
            raise DuplicateDocumentException("User", "email", email)
        except PyMongoError as e:
            logger.error("user_create_failed", error=str(e), email=email)
            raise RepositoryException(
                f"Failed to create user: {str(e)}",
                details={"email": email, "error": str(e)}
            )

    async def find_by_email(
        self,
        email: str,
    ) -> Optional[User]:
        with repository_errors(logger, "user_find_by_email_failed", "find user by email", email=email):
            return await self.model.find_one({"email": email.lower()})

    async def find_by_google_id(
        self,
        google_id: str,
    ) -> Optional[User]:
        with repository_errors(
            logger, "user_find_by_google_id_failed", "find user by google_id", google_id=google_id
        ):
            return await self.model.find_one({"google_id": google_id})

    async def _set_fields(self, user_id: PydanticObjectId, **fields: object) -> Optional[User]:
        """Update account fields and return the saved document."""
        return await self.model.find_one({"_id": user_id}).update(
            {"$set": {**fields, "updated_at": datetime.now(timezone.utc)}},
            response_type=UpdateResponse.NEW_DOCUMENT,
        )

    async def link_google_account(
        self,
        user_id: PydanticObjectId,
        google_id: str,
    ) -> Optional[User]:
        with repository_errors(
            logger, "google_account_link_failed", "link Google account", user_id=str(user_id)
        ):
            user = await self._set_fields(user_id, google_id=google_id, is_verified=True)
            if user:
                logger.info("google_account_linked", user_id=str(user_id), google_id=google_id)
            return user

    async def find_by_id(
        self,
        user_id: PydanticObjectId,
    ) -> Optional[User]:
        with repository_errors(
            logger, "user_find_by_id_failed", "find user by ID", user_id=str(user_id)
        ):
            return await self.model.find_one({"_id": user_id})

    async def update_password(
        self,
        user_id: PydanticObjectId,
        hashed_password: Optional[str],
    ) -> Optional[User]:
        with repository_errors(
            logger, "user_password_update_failed", "update password", user_id=str(user_id)
        ):
            user = await self._set_fields(user_id, hashed_password=hashed_password)
            if user:
                logger.info("user_password_updated", user_id=str(user_id))
            return user

    async def update_last_login(
        self,
        user_id: PydanticObjectId,
    ) -> bool:
        with repository_errors(
            logger, "user_last_login_update_failed", "update last login", user_id=str(user_id)
        ):
            res = await self.model.find_one({"_id": user_id}).update(
                {
                    "$set": {"last_login": datetime.now(timezone.utc)},
                    "$inc": {"login_count": 1},
                }
            )
            logger.debug("user_last_login_updated", user_id=str(user_id))
            return res is not None

    async def update_preferences(
        self,
        user_id: PydanticObjectId,
        preferences: dict,
    ) -> Optional[User]:
        with repository_errors(
            logger, "user_preferences_update_failed", "update preferences", user_id=str(user_id)
        ):
            user = await self._set_fields(user_id, preferences=preferences)
            if user:
                logger.info("user_preferences_updated", user_id=str(user_id))
            return user

    async def email_exists(
        self,
        email: str,
    ) -> bool:
        count = await self.model.find({"email": email.lower()}).count()
        return count > 0

    async def store_verification_token(
        self,
        user_id: PydanticObjectId,
        expires_in_hours: int = 24,
    ) -> tuple[str, User]:
        token = secrets.token_urlsafe(32)
        user = await self._set_fields(
            user_id,
            verification_token=token,
            verification_token_expires_at=datetime.now(timezone.utc) + timedelta(hours=expires_in_hours),
        )
        if not user:
            raise ValueError("User not found")
        return token, user

    async def find_by_verification_token(
        self,
        token: str,
    ) -> Optional[User]:
        with repository_errors(logger, "user_find_by_token_failed", "find user by verification token"):
            return await self.model.find_one({"verification_token": token})

    async def clear_verification_token(
        self,
        user_id: PydanticObjectId,
    ) -> Optional[User]:
        return await self._set_fields(
            user_id, verification_token=None, verification_token_expires_at=None, is_verified=True
        )
