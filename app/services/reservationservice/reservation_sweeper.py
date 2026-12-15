import asyncio
import logging

from app.config.settings import settings
from app.dependencies import build_reservation_service

logger = logging.getLogger(__name__)

SWEEP_LOCK_KEY = "smartpark:locks:reservation-sweep"


async def sweep_reservations(backend, cache):
    """One sweep. With Redis, a SET NX lock lets only one instance sweep per tick; without Redis every instance sweeps."""
    # shortcut: the lock is not released; it expires after half the interval so the next tick can sweep again.
    if cache is not None and not await cache.acquire_lock(SWEEP_LOCK_KEY, max(1, settings.RESERVATION_SWEEP_INTERVAL_SECONDS // 2)):
        return []
    return await build_reservation_service(backend, cache).resolve_no_shows()


def start_reservation_sweeper(app):
    """Start the background sweeper on app.state; None when RESERVATION_SWEEP_INTERVAL_SECONDS is 0."""
    interval = settings.RESERVATION_SWEEP_INTERVAL_SECONDS
    if interval <= 0:
        return None
    return asyncio.create_task(_sweep_forever(app, interval), name="reservation-sweeper")


async def _sweep_forever(app, interval):
    while True:
        try:
            await sweep_reservations(app.state.backend, app.state.redis_cache)
        except Exception:
            logger.exception("Reservation no-show sweep failed")
        await asyncio.sleep(interval)
