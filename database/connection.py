import time
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from configs.config import settings
from configs.logger import get_logger

logger = get_logger("database_connection")

Base = declarative_base()

# Global engine and session maker references that can be reconfigured on fallback
engine = None
SessionLocal = None

def configure_db(url: str):
    """
    Configures the SQLAlchemy engine and session maker.
    Configures SQLite-specific arguments if using a SQLite URL.
    """
    global engine, SessionLocal
    connect_args = {}
    if url.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
        
    engine = create_engine(
        url,
        pool_pre_ping=True,
        connect_args=connect_args
    )
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Initial configuration using the DATABASE_URL from settings
configure_db(settings.DATABASE_URL)

def get_db():
    """
    Dependency generator for FastAPI routes to get a database session.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_db(retries: int = 3, delay: int = 1):
    """
    Initialize the database by creating all tables.
    If MySQL connection fails, automatically falls back to a local SQLite database.
    """
    global engine, SessionLocal
    logger.info("Initializing database connection...")
    
    if "mysql" in settings.DATABASE_URL:
        for i in range(retries):
            try:
                # Test connection and create tables
                import database.models
                Base.metadata.create_all(bind=engine)
                logger.info("Successfully connected to MySQL database and verified tables.")
                return
            except Exception as e:
                logger.warning(
                    f"MySQL connection attempt {i+1}/{retries} failed. Error: {e}"
                )
                if i < retries - 1:
                    time.sleep(delay)
        
        # MySQL failed, fall back to SQLite
        sqlite_url = "sqlite:///telemetry.db"
        logger.warning(
            f"[SRE WARNING] MySQL is unavailable. Falling back to local SQLite database: {sqlite_url}"
        )
        configure_db(sqlite_url)

    # Initialize SQLite database
    try:
        import database.models
        Base.metadata.create_all(bind=engine)
        logger.info("Successfully initialized SQLite database.")
    except Exception as e:
        logger.critical(f"Failed to initialize SQLite database: {e}")
        raise RuntimeError("Database initialization failed") from e
