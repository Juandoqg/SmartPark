from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.repositories.parking_spaces import postgres_parking_space_repository as module


@pytest.mark.asyncio
async def test_update_ignores_service_updated_at_and_sets_it_in_sql(monkeypatch):
    connection = AsyncMock()
    connection.fetchrow.return_value = None
    pool = MagicMock()
    pool.acquire.return_value.__aenter__.return_value = connection
    monkeypatch.setattr(module.PostgresDB, "get_pool", lambda: pool)

    await module.PostgresParkingSpaceRepository().update(
        "00000000-0000-0000-0000-000000000001",
        {"status": "out_of_service", "updated_at": datetime.now(timezone.utc)},
    )

    sql, *values = connection.fetchrow.await_args.args
    assert "status=$2" in sql and "updated_at=NOW()" in sql
    assert values[1:] == ["out_of_service"]
