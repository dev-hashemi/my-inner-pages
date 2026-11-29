"""Common error handling for MongoDB-backed repositories."""

from collections.abc import Iterator
from contextlib import contextmanager

from pymongo.errors import PyMongoError
from structlog.stdlib import BoundLogger

from app.core.exceptions import RepositoryException


@contextmanager
def repository_errors(
    logger: BoundLogger, event: str, operation: str, **context: str
) -> Iterator[None]:
    """Translate a driver failure while retaining the operation's log event and identifiers."""
    try:
        yield
    except PyMongoError as exc:
        details = {**context, "error": str(exc)}
        logger.error(event, **details)
        raise RepositoryException(f"Failed to {operation}: {exc}", details=details) from exc
