"""Test isolation: every test gets a fresh SQLite file, a fresh local vector index,
MOCK LLM, and seeded simulated data. No network or paid APIs are used."""
import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
os.environ.update({"LLM_PROVIDER": "mock", "VECTOR_BACKEND": "local", "EMBEDDING_BACKEND": "hashing",
                   "SEED_ON_STARTUP": "true", "DATABASE_URL": "sqlite:///:memory:"})

from app import database  # noqa: E402
from app.config import reload_settings  # noqa: E402
from app.llm.providers import MockProvider, set_provider  # noqa: E402
from app.memory.service import MemoryService, set_memory_service  # noqa: E402
from app.memory.vector_store import HashingEmbedder, LocalVectorStore  # noqa: E402
from app.seed.seeder import seed  # noqa: E402


@pytest.fixture
def env(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'test.db'}"
    os.environ["DATABASE_URL"] = db_url
    os.environ["VECTOR_DIR"] = str(tmp_path / "vec")
    reload_settings()
    database.configure_database(db_url)
    database.init_db()
    set_provider(MockProvider())
    memory = MemoryService(LocalVectorStore(tmp_path / "vec", HashingEmbedder()))
    set_memory_service(memory)
    with database.session_scope() as db:
        seed(db, memory)
    yield {"tmp": tmp_path, "db_url": db_url, "memory": memory}
    set_memory_service(None)
    set_provider(None)


@pytest.fixture
def db(env):
    s = database.SessionLocal()
    yield s
    s.rollback()
    s.close()


@pytest.fixture
def memory(env):
    return env["memory"]


@pytest.fixture
def client(env):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c
