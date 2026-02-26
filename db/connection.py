"""Database connection management supporting SQLite and PostgreSQL."""

from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

import config
from db.models import Base

_engine = None
_SessionFactory = None


def get_engine():
    global _engine
    if _engine is None:
        connect_args = {}
        if config.DATABASE_URL.startswith("sqlite"):
            connect_args["check_same_thread"] = False
        _engine = create_engine(
            config.DATABASE_URL,
            connect_args=connect_args,
            echo=False,
            pool_pre_ping=True,
        )
    return _engine


def get_session_factory():
    global _SessionFactory
    if _SessionFactory is None:
        _SessionFactory = sessionmaker(bind=get_engine())
    return _SessionFactory


def init_db():
    """Create all tables. Safe to call multiple times."""
    engine = get_engine()
    Base.metadata.create_all(engine)
    _seed_default_weights(engine)


def _seed_default_weights(engine):
    """Insert default scoring weights if they don't exist."""
    from db.models import ScoringWeight

    factory = sessionmaker(bind=engine)
    session = factory()
    try:
        if session.query(ScoringWeight).count() == 0:
            defaults = [
                ("pain", 1.0),
                ("market", 1.0),
                ("feasibility", 1.0),
                ("timing", 1.0),
                ("monetization", 1.0),
            ]
            for dim, w in defaults:
                session.add(ScoringWeight(dimension=dim, weight=w))
            session.commit()
    finally:
        session.close()


@contextmanager
def get_session() -> Session:
    """Provide a transactional session scope."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
