"""Base scraper abstract class and shared data structures."""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone

from db.connection import get_session
from db.models import RawSignal

logger = logging.getLogger(__name__)


@dataclass
class RawSignalData:
    """Data transfer object for a scraped signal before DB persistence."""

    source: str
    source_url: str = ""
    title: str = ""
    body: str = ""
    author: str = ""
    score: int = 0
    comment_count: int = 0
    created_at: datetime | None = None
    subreddit: str | None = None
    tags: list[str] = field(default_factory=list)
    metadata_json: dict = field(default_factory=dict)


class BaseScraper(ABC):
    """Abstract base class for all opportunity scrapers."""

    def __init__(self):
        self.logger = logging.getLogger(self.__class__.__qualname__)

    @abstractmethod
    def scrape(self) -> list[RawSignalData]:
        """Scrape the source and return raw signal data.

        Subclasses MUST implement this method.
        """

    def save_signals(self, signals: list[RawSignalData]) -> int:
        """Persist scraped signals to the database. Returns count saved."""
        if not signals:
            self.logger.info("No signals to save.")
            return 0

        saved = 0
        with get_session() as session:
            for sig in signals:
                try:
                    record = RawSignal(
                        source=sig.source,
                        source_url=sig.source_url,
                        title=sig.title,
                        body=sig.body,
                        author=sig.author,
                        score=sig.score,
                        comment_count=sig.comment_count,
                        created_at=sig.created_at or datetime.now(timezone.utc),
                        scraped_at=datetime.now(timezone.utc),
                        subreddit=sig.subreddit,
                        tags=sig.tags,
                        metadata_json=sig.metadata_json,
                    )
                    session.add(record)
                    saved += 1
                except Exception:
                    self.logger.exception("Failed to save signal: %s", sig.source_url)

        self.logger.info("Saved %d / %d signals to database.", saved, len(signals))
        return saved

    def run(self) -> list[RawSignalData]:
        """Execute the full scrape-and-save pipeline."""
        self.logger.info("Starting scraper: %s", self.__class__.__name__)
        try:
            signals = self.scrape()
            self.logger.info("Scraped %d signals.", len(signals))
            self.save_signals(signals)
            return signals
        except Exception:
            self.logger.exception("Scraper %s failed.", self.__class__.__name__)
            return []
