
import os
import sys
from pathlib import Path

# Add project root to Python import path
ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# Set test environment before importing application modules
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = "sqlite:///./test_mediassist.db"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-123456"

import pytest
from fastapi.testclient import TestClient

import models
from database import engine
from main import app


@pytest.fixture(scope="session")
def client():
    Base = models.Base

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    with TestClient(app) as c:
        yield c

    Base.metadata.drop_all(bind=engine)