from datetime import datetime, timezone
from unittest.mock import AsyncMock
import pytest
from app.repositories.ports import RepositoryConflictError
from app.schemas.user_schema import UserCreate
from app.services.userservice.user_service_impl import UserAlreadyExistsError, UserServiceImpl


@pytest.mark.asyncio
async def test_create_sets_utc_timestamp_and_normalized_email():
    user_repository = AsyncMock()
    user_repository.create.return_value = {"id": "1"}
    service = UserServiceImpl(user_repository=user_repository, vehicle_repository=AsyncMock())
    result = await service.create(UserCreate(full_name="Ana Pérez", email="ANA@example.com", phone="3001234567", password="ClaveSegura123"))
    data = user_repository.create.await_args.args[0]
    assert data["email"] == "ana@example.com"
    assert isinstance(data["created_at"], datetime)
    assert data["created_at"].tzinfo == timezone.utc
    assert data["password_hash"] != "ClaveSegura123"
    assert data["role"] == "user"
    assert result == {"id": "1"}


@pytest.mark.asyncio
async def test_duplicate_email_becomes_domain_error():
    user_repository = AsyncMock()
    user_repository.create.side_effect = RepositoryConflictError("duplicate")
    service = UserServiceImpl(user_repository=user_repository, vehicle_repository=AsyncMock())
    with pytest.raises(UserAlreadyExistsError):
        await service.create(UserCreate(full_name="Ana Pérez", email="ana@example.com", phone="3001234567", password="ClaveSegura123"))


def test_service_requires_injected_repositories():
    with pytest.raises(TypeError):
        UserServiceImpl()


@pytest.mark.asyncio
async def test_mongo_user_repository_translates_duplicate_email(monkeypatch):
    from pymongo.errors import DuplicateKeyError
    from app.repositories.users.mongo_user_repository import MongoUserRepository
    collection = AsyncMock()
    collection.insert_one.side_effect = DuplicateKeyError("duplicate")
    collection.update_one.side_effect = DuplicateKeyError("duplicate")
    monkeypatch.setattr(MongoUserRepository, "collection", staticmethod(lambda: collection))
    with pytest.raises(RepositoryConflictError):
        await MongoUserRepository.create({"email": "ana@example.com"})
    with pytest.raises(RepositoryConflictError):
        await MongoUserRepository.update("507f1f77bcf86cd799439011", {"email": "ana@example.com"})
