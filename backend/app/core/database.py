from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker
from app.core.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
if engine.dialect.name == 'mysql':
    @event.listens_for(engine, 'checkout')
    def enforce_utc(dbapi_connection, connection_record, connection_proxy):
        # Application timestamps and historical monitoring DATETIME values are UTC.
        # Do not inherit the server's global/local timezone after a restart.
        with dbapi_connection.cursor() as cursor:
            cursor.execute("SET SESSION time_zone = '+00:00'")

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
