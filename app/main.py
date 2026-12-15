import asyncio
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from app.config.settings import settings
from app.database.backend import create_backend
from app.controllers.user_controller import router as user_router
from app.controllers.vehicle_controller import router as vehicle_router
from app.controllers.parking_controller import router as parking_router
from app.controllers.parking_space_controller import router as parking_space_router
from app.database.redis_cache import RedisCache
from app.controllers.auth_controller import router as auth_router
from app.controllers.tariff_controller import root_router as tariff_root_router
from app.controllers.tariff_controller import router as tariff_router
from app.controllers.reservation_controller import router as reservation_router
from app.controllers.parking_session_controller import router as parking_session_router
from app.controllers.report_controller import router as report_router
from app.controllers.payment_controller import router as payment_router
from app.controllers.alert_controller import router as alert_router
from app.controllers.event_controller import router as event_router
from app.services.reservationservice.reservation_sweeper import start_reservation_sweeper


@asynccontextmanager
async def lifespan(app: FastAPI):
    if len(settings.JWT_SECRET_KEY) < 32 or settings.JWT_SECRET_KEY.startswith("replace-with-"):
        raise RuntimeError("JWT_SECRET_KEY debe tener al menos 32 caracteres; configúrala en .env")
    backend = create_backend()
    await backend.connect()
    app.state.backend = backend
    app.state.redis_cache = None
    sweeper = None
    try:
        if settings.REDIS_ENABLED:
            app.state.redis_cache = await RedisCache.connect()
        sweeper = start_reservation_sweeper(app)
        yield
    finally:
        try:
            if sweeper is not None:
                sweeper.cancel()
                with suppress(asyncio.CancelledError):
                    await sweeper
            if app.state.redis_cache is not None:
                await app.state.redis_cache.close()
        finally:
            await backend.close()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="SmartPark - Sistema inteligente de gestión de parqueaderos",
    lifespan=lifespan,
)
app.include_router(user_router, prefix=settings.API_V1_PREFIX)
app.include_router(auth_router, prefix=settings.API_V1_PREFIX)
app.include_router(vehicle_router, prefix=settings.API_V1_PREFIX)
app.include_router(parking_router, prefix=settings.API_V1_PREFIX)
app.include_router(parking_space_router, prefix=settings.API_V1_PREFIX)
app.include_router(tariff_router, prefix=settings.API_V1_PREFIX)
app.include_router(tariff_root_router, prefix=settings.API_V1_PREFIX)
app.include_router(reservation_router, prefix=settings.API_V1_PREFIX)
app.include_router(parking_session_router, prefix=settings.API_V1_PREFIX)
app.include_router(report_router, prefix=settings.API_V1_PREFIX)
app.include_router(payment_router, prefix=settings.API_V1_PREFIX)
app.include_router(alert_router, prefix=settings.API_V1_PREFIX)
app.include_router(event_router, prefix=settings.API_V1_PREFIX)
# React build (frontend/dist, `npm run build`); mounted after the API routers so /api/v1 keeps priority.
FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if FRONTEND_DIST.is_dir():
    app.mount("/app", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")


@app.get("/health", tags=["Health"])
async def health_check():
    return {"status": "UP", "application": settings.APP_NAME, "version": settings.APP_VERSION}
