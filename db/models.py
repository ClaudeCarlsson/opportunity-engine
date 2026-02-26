"""SQLAlchemy ORM models for the opportunity discovery engine."""

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    JSON,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class RawSignal(Base):
    """A raw pain signal scraped from an online source."""

    __tablename__ = "raw_signals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source = Column(String(50), nullable=False, index=True)
    source_url = Column(String(2048))
    title = Column(String(1024))
    body = Column(Text)
    author = Column(String(256))
    score = Column(Integer, default=0)
    comment_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    scraped_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    subreddit = Column(String(100))
    tags = Column(JSON)
    metadata_json = Column(JSON)

    extracted_pains = relationship("ExtractedPain", back_populates="raw_signal")


class ExtractedPain(Base):
    """An AI-extracted pain point from a raw signal."""

    __tablename__ = "extracted_pains"

    id = Column(Integer, primary_key=True, autoincrement=True)
    raw_signal_id = Column(Integer, ForeignKey("raw_signals.id"), nullable=False, index=True)
    pain_description = Column(Text, nullable=False)
    who = Column(String(256))
    what_broken = Column(Text)
    current_workaround = Column(Text)
    intensity = Column(Float)
    frequency_indicator = Column(String(50))
    willingness_to_pay = Column(Float)
    extracted_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    metadata_json = Column(JSON)

    raw_signal = relationship("RawSignal", back_populates="extracted_pains")
    opportunity_id = Column(Integer, ForeignKey("opportunities.id"), index=True)
    opportunity = relationship("Opportunity", back_populates="extracted_pains")


class Opportunity(Base):
    """A clustered product opportunity derived from multiple pain signals."""

    __tablename__ = "opportunities"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(512), nullable=False)
    slug = Column(String(256), unique=True, index=True)
    description = Column(Text)
    category = Column(String(128), index=True)
    who = Column(String(256))
    pain_summary = Column(Text)
    signal_count = Column(Integer, default=0)
    avg_intensity = Column(Float, default=0.0)

    # Validation results
    search_volume = Column(Integer)
    competitor_count = Column(Integer)
    competitor_details = Column(JSON)
    revenue_signals = Column(JSON)
    trend_direction = Column(String(20))
    ai_verdict = Column(Text)
    validated_at = Column(DateTime)

    # Scores
    pain_score = Column(Float, default=0.0)
    market_score = Column(Float, default=0.0)
    feasibility_score = Column(Float, default=0.0)
    timing_score = Column(Float, default=0.0)
    monetization_score = Column(Float, default=0.0)
    overall_score = Column(Float, default=0.0, index=True)

    # Build spec
    build_spec = Column(JSON)

    # Status
    status = Column(String(20), default="new", index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    extracted_pains = relationship("ExtractedPain", back_populates="opportunity")
    feedback_entries = relationship("Feedback", back_populates="opportunity")


class Feedback(Base):
    """User feedback on an opportunity for learning loop."""

    __tablename__ = "feedback"

    id = Column(Integer, primary_key=True, autoincrement=True)
    opportunity_id = Column(Integer, ForeignKey("opportunities.id"), nullable=False, index=True)
    rating = Column(Integer, nullable=False)  # 1-5
    decision = Column(String(20))  # "pursue", "skip", "revisit"
    notes = Column(Text)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    opportunity = relationship("Opportunity", back_populates="feedback_entries")


class ScoringWeight(Base):
    """Adjustable weights for the scoring algorithm, learned from feedback."""

    __tablename__ = "scoring_weights"

    id = Column(Integer, primary_key=True, autoincrement=True)
    dimension = Column(String(50), unique=True, nullable=False)
    weight = Column(Float, nullable=False, default=1.0)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class PipelineRun(Base):
    """Tracks each pipeline execution."""

    __tablename__ = "pipeline_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    started_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    finished_at = Column(DateTime)
    status = Column(String(20), default="running")
    signals_scraped = Column(Integer, default=0)
    pains_extracted = Column(Integer, default=0)
    opportunities_created = Column(Integer, default=0)
    total_cost_usd = Column(Float, default=0.0)
    error_log = Column(Text)
    config_snapshot = Column(JSON)


class CostLog(Base):
    """Tracks AI API costs per call."""

    __tablename__ = "cost_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    pipeline_run_id = Column(Integer, ForeignKey("pipeline_runs.id"), index=True)
    model = Column(String(100))
    input_tokens = Column(Integer, default=0)
    output_tokens = Column(Integer, default=0)
    cost_usd = Column(Float, default=0.0)
    purpose = Column(String(100))
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
