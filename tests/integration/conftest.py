"""Throwaway MongoDB, Redis and PostgreSQL containers for the integration suite.

Opt-in: `pytest -m integration`. Containers get random host ports, readiness is checked with
real protocol calls, and they are removed when the session ends (even after a failure).
"""

import asyncio
import os
import secrets
import shutil
import subprocess
import time

import asyncpg
import pytest

from tests.integration.support import ADMIN_EMAIL, configure
from tests.integration.support import staff as build_staff

pytestmark = pytest.mark.integration

BACKENDS = ("mongodb", "postgresql")
CONTAINERS = {"mongo": "sp-it-mongo", "redis": "sp-it-redis", "pg": "sp-it-pg"}
PG_PASSWORD = f"it-{secrets.token_hex(8)}"


def _docker(*args, timeout=120, check=True):
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout, check=check)


def _docker_problem():
    if shutil.which("docker") is None:
        return "the docker CLI is not installed"
    try:
        _docker("info", timeout=60)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        return f"the docker daemon is not reachable ({exc.__class__.__name__})"
    return None


def _start_container(name, image, container_port, *env):
    _docker("rm", "-f", name, check=False)  # leftover from an aborted run
    args = ["run", "-d", "--name", name, "-p", f"127.0.0.1::{container_port}"]
    for item in env:
        args += ["-e", item]
    _docker(*args, image, timeout=900)
    mapping = _docker("port", name, f"{container_port}/tcp").stdout.strip().splitlines()[0]
    return int(mapping.rsplit(":", 1)[1])


def _wait_until(label, probe, timeout=90.0):
    deadline = time.monotonic() + timeout
    while True:
        try:
            probe()
            return
        except Exception as exc:  # the server is still starting; keep probing until the deadline
            if time.monotonic() > deadline:
                raise RuntimeError(f"{label} did not become ready: {exc}") from exc
            time.sleep(0.5)


async def _pg_run(url, sql):
    connection = await asyncpg.connect(url, timeout=5)
    try:
        return await connection.fetchval(sql)
    finally:
        await connection.close()


def _mongo_ping(port):
    from pymongo import MongoClient

    with MongoClient(f"mongodb://127.0.0.1:{port}", serverSelectionTimeoutMS=2000) as client:
        client.admin.command("ping")


def _redis_ping(port):
    import redis

    redis.Redis(host="127.0.0.1", port=port, socket_timeout=2).ping()


@pytest.fixture(scope="session", autouse=True)
def integration_stack():
    problem = _docker_problem()
    if problem:
        pytest.skip(f"integration suite needs Docker: {problem}")

    previous = {key: os.environ.get(key) for key in (
        "JWT_SECRET_KEY", "ADMIN_EMAIL", "MONGODB_URL", "MONGODB_DATABASE", "POSTGRES_URL", "REDIS_ENABLED", "REDIS_URL",
        "REDIS_AVAILABILITY_TTL_SECONDS",
    )}
    started = []
    try:
        started.append(CONTAINERS["mongo"])
        mongo_port = _start_container(CONTAINERS["mongo"], "mongo:7", 27017)
        started.append(CONTAINERS["redis"])
        redis_port = _start_container(CONTAINERS["redis"], "redis:7", 6379)
        started.append(CONTAINERS["pg"])
        pg_port = _start_container(CONTAINERS["pg"], "postgres:16", 5432, f"POSTGRES_PASSWORD={PG_PASSWORD}")

        _wait_until("MongoDB", lambda: _mongo_ping(mongo_port))
        _wait_until("Redis", lambda: _redis_ping(redis_port))
        admin_url = f"postgresql://postgres:{PG_PASSWORD}@127.0.0.1:{pg_port}/postgres"
        _wait_until("PostgreSQL", lambda: asyncio.run(_pg_run(admin_url, "select 1")))

        suffix = secrets.token_hex(4)
        pg_db = f"it_{suffix}"
        asyncio.run(_pg_execute(admin_url, f'CREATE DATABASE "{pg_db}"'))
        os.environ.update({
            "JWT_SECRET_KEY": secrets.token_urlsafe(48),
            "ADMIN_EMAIL": ADMIN_EMAIL,
            "MONGODB_URL": f"mongodb://127.0.0.1:{mongo_port}",
            "MONGODB_DATABASE": f"smartpark_it_{suffix}",
            "POSTGRES_URL": f"postgresql://postgres:{PG_PASSWORD}@127.0.0.1:{pg_port}/{pg_db}",
            "REDIS_ENABLED": "true",
            "REDIS_URL": f"redis://127.0.0.1:{redis_port}/0",
            "REDIS_AVAILABILITY_TTL_SECONDS": "30",  # the tests must not depend on the developer's .env
        })
        yield
    finally:
        for name in started:
            _docker("rm", "-f", name, check=False)
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


async def _pg_execute(url, sql):
    connection = await asyncpg.connect(url, timeout=5)
    try:
        await connection.execute(sql)
    finally:
        await connection.close()


@pytest.fixture(scope="module", params=BACKENDS)
def backend(request):
    return request.param


@pytest.fixture(scope="module")
def api(backend):
    """The real app (lifespan included) bound to one backend for this test module."""
    from fastapi.testclient import TestClient

    from app.main import app

    configure(backend)
    with TestClient(app) as client:
        yield client


@pytest.fixture(scope="module")
def staff(api):
    return build_staff(api)
