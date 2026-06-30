from unittest.mock import patch
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from database.connection import Base, get_db
from backend.main import app

@pytest.fixture(scope="function")
def db_session():
    """
    Fixture that provides an in-memory SQLite database session for testing.
    This avoids needing a running MySQL instance for unit testing.
    """
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = Session()
    
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)

@pytest.fixture(autouse=True)
def mock_init_db():
    """
    Automatically mock database initialization on startup so FastAPI doesn't
    attempt to connect to MySQL during testing.
    """
    with patch("backend.main.init_db") as mock:
        yield mock

@pytest.fixture(autouse=True)
def override_db(db_session):
    """
    Automatically override the FastAPI database dependency to use the
    in-memory SQLite session for all API tests.
    """
    app.dependency_overrides[get_db] = lambda: db_session
    yield
    app.dependency_overrides.clear()
