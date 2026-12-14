import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


def _text(value):
    return None if value is None else str(value)


async def record_event(repository, type, parking_id, entity_id, user_id, payload=None):
    """Best-effort: a missing or failing event repository never fails the business operation."""
    if repository is None:
        return
    event = {
        "type": type, "parking_id": _text(parking_id), "entity_id": _text(entity_id),
        "user_id": _text(user_id), "payload": payload or {}, "created_at": datetime.now(timezone.utc),
    }
    try:
        await repository.record(event)
    except Exception:
        logger.exception("Could not record event %s", type)
