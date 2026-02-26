"""Feedback recording and retrieval for the opportunity learning loop."""

import logging
from datetime import datetime, timezone

from sqlalchemy.orm import joinedload

from db.connection import get_session
from db.models import Feedback, Opportunity

logger = logging.getLogger(__name__)

VALID_RATINGS = range(1, 6)
VALID_DECISIONS = ("pursue", "skip", "revisit")

DECISION_TO_STATUS = {
    "pursue": "pursuing",
    "skip": "skipped",
    "revisit": "revisit",
}


class FeedbackTracker:
    """Records and retrieves user feedback on scored opportunities."""

    def record(
        self,
        opportunity_id: int,
        rating: int,
        decision: str,
        notes: str = "",
    ) -> Feedback:
        """Record feedback for an opportunity.

        Args:
            opportunity_id: ID of the opportunity being rated.
            rating: User rating from 1 (bad) to 5 (great).
            decision: One of "pursue", "skip", or "revisit".
            notes: Optional free-text notes.

        Returns:
            The created Feedback record.

        Raises:
            ValueError: If rating or decision is invalid.
            LookupError: If opportunity_id does not exist.
        """
        if rating not in VALID_RATINGS:
            raise ValueError(
                f"Rating must be between 1 and 5, got {rating}"
            )
        if decision not in VALID_DECISIONS:
            raise ValueError(
                f"Decision must be one of {VALID_DECISIONS}, got '{decision}'"
            )

        try:
            with get_session() as session:
                opportunity = session.get(Opportunity, opportunity_id)
                if opportunity is None:
                    raise LookupError(
                        f"Opportunity with id {opportunity_id} not found"
                    )

                feedback = Feedback(
                    opportunity_id=opportunity_id,
                    rating=rating,
                    decision=decision,
                    notes=notes,
                )
                session.add(feedback)

                opportunity.status = DECISION_TO_STATUS[decision]
                opportunity.updated_at = datetime.now(timezone.utc)

                session.flush()

                # Eagerly load all attributes and the relationship so they
                # survive after detachment from the session.
                _ = feedback.id
                _ = feedback.rating
                _ = feedback.decision
                _ = feedback.notes
                _ = feedback.created_at
                _ = feedback.opportunity

                # Detach so the commit/close cycle doesn't expire attributes
                session.expunge(feedback)

                logger.info(
                    "Recorded feedback for opportunity %d: rating=%d decision=%s",
                    opportunity_id,
                    rating,
                    decision,
                )
                return feedback

        except (ValueError, LookupError):
            raise
        except Exception:
            logger.exception(
                "Failed to record feedback for opportunity %d", opportunity_id
            )
            raise

    def get_feedback(self, opportunity_id: int) -> list[Feedback]:
        """Return all feedback entries for a single opportunity.

        Args:
            opportunity_id: The opportunity to look up.

        Returns:
            List of Feedback records, ordered by creation time descending.
        """
        try:
            with get_session() as session:
                results = (
                    session.query(Feedback)
                    .options(joinedload(Feedback.opportunity))
                    .filter(Feedback.opportunity_id == opportunity_id)
                    .order_by(Feedback.created_at.desc())
                    .all()
                )
                # Detach from session so callers can use them freely
                session.expunge_all()
                return results
        except Exception:
            logger.exception(
                "Failed to retrieve feedback for opportunity %d",
                opportunity_id,
            )
            raise

    def get_all_feedback(self) -> list[Feedback]:
        """Return every feedback record in the database.

        Returns:
            List of all Feedback records, most recent first.
        """
        try:
            with get_session() as session:
                results = (
                    session.query(Feedback)
                    .options(joinedload(Feedback.opportunity))
                    .order_by(Feedback.created_at.desc())
                    .all()
                )
                session.expunge_all()
                return results
        except Exception:
            logger.exception("Failed to retrieve all feedback")
            raise
