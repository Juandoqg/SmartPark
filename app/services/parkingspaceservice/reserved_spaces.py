from datetime import datetime, timezone

from app.config.settings import settings


async def sync_reserved_spaces(space_repository, cache=None, parking_id=None):
    """Lazily flip available <-> reserved for hold windows; occupied and out_of_service are never touched."""
    if space_repository is None:
        return []
    affected = await space_repository.sync_reserved(
        parking_id, datetime.now(timezone.utc),
        settings.RESERVATION_HOLD_MINUTES_BEFORE, settings.RESERVATION_CONFIRM_GRACE_MINUTES,
    )
    if cache:
        for changed_parking_id in set(affected or []):
            await cache.invalidate_parking_spaces(changed_parking_id)
    return affected
