"""Weight adjustment algorithm that learns from user feedback."""

import logging
import statistics
from datetime import datetime, timezone

from sqlalchemy.orm import joinedload

from db.connection import get_session
from db.models import Feedback, Opportunity, ScoringWeight

logger = logging.getLogger(__name__)

SCORE_DIMENSIONS = ("pain", "market", "feasibility", "timing", "monetization")
TARGET_WEIGHT_SUM = float(len(SCORE_DIMENSIONS))  # 5.0
DEFAULT_WEIGHT = 1.0
DEFAULT_LEARNING_RATE = 0.1


def _dimension_attr(dimension: str) -> str:
    """Map a dimension name to its Opportunity column name."""
    return f"{dimension}_score"


class WeightLearner:
    """Adjusts scoring weights based on user feedback patterns.

    The algorithm compares average user ratings for opportunities whose
    individual dimension scores fall above vs. below the median for that
    dimension.  Dimensions where high scores correlate with high user
    ratings get their weight increased; dimensions where that correlation
    is weak or inverted get their weight decreased.

    Weights are normalised so they always sum to TARGET_WEIGHT_SUM (5.0).
    """

    def __init__(self, learning_rate: float = DEFAULT_LEARNING_RATE):
        if not 0 < learning_rate <= 1:
            raise ValueError("learning_rate must be in (0, 1]")
        self.learning_rate = learning_rate

    def adjust_weights(self) -> dict[str, float]:
        """Run one learning step and persist updated weights.

        Returns:
            Mapping of dimension name to its new weight value.

        Raises:
            RuntimeError: If there is not enough feedback data to learn from
                          (need at least 3 records).
        """
        try:
            with get_session() as session:
                feedback_rows = (
                    session.query(Feedback)
                    .options(joinedload(Feedback.opportunity))
                    .all()
                )

                if len(feedback_rows) < 3:
                    raise RuntimeError(
                        f"Need at least 3 feedback records to learn, "
                        f"got {len(feedback_rows)}"
                    )

                # Build parallel lists: per-dimension scores and ratings
                dim_scores: dict[str, list[float]] = {
                    d: [] for d in SCORE_DIMENSIONS
                }
                ratings: list[float] = []

                for fb in feedback_rows:
                    opp = fb.opportunity
                    if opp is None:
                        continue
                    ratings.append(float(fb.rating))
                    for dim in SCORE_DIMENSIONS:
                        value = getattr(opp, _dimension_attr(dim))
                        dim_scores[dim].append(
                            float(value) if value is not None else 0.0
                        )

                if len(ratings) < 3:
                    raise RuntimeError(
                        "Not enough valid feedback with linked opportunities"
                    )

                # Load current weights
                current = self._load_weights(session)

                # Calculate adjustments
                new_weights: dict[str, float] = {}
                for dim in SCORE_DIMENSIONS:
                    scores = dim_scores[dim]
                    median_score = statistics.median(scores)

                    above_ratings: list[float] = []
                    below_ratings: list[float] = []

                    for score, rating in zip(scores, ratings):
                        if score >= median_score:
                            above_ratings.append(rating)
                        else:
                            below_ratings.append(rating)

                    # If all scores are on one side of the median, skip
                    if not above_ratings or not below_ratings:
                        new_weights[dim] = current.get(dim, DEFAULT_WEIGHT)
                        continue

                    avg_above = statistics.mean(above_ratings)
                    avg_below = statistics.mean(below_ratings)

                    # Positive delta means higher scores correlate with higher
                    # ratings -- we should increase the weight for this dimension.
                    delta = avg_above - avg_below

                    # Normalise delta to roughly [-1, 1] by dividing by the
                    # rating scale range (4 = 5 - 1).
                    normalised_delta = delta / 4.0

                    old_weight = current.get(dim, DEFAULT_WEIGHT)
                    adjusted = old_weight + self.learning_rate * normalised_delta

                    # Clamp to prevent negative or extreme weights
                    adjusted = max(0.1, min(adjusted, 3.0))
                    new_weights[dim] = adjusted

                # Normalise so weights sum to TARGET_WEIGHT_SUM
                raw_sum = sum(new_weights.values())
                if raw_sum > 0:
                    scale = TARGET_WEIGHT_SUM / raw_sum
                    new_weights = {
                        d: round(w * scale, 4) for d, w in new_weights.items()
                    }

                # Persist
                self._save_weights(session, new_weights)

                logger.info("Weights adjusted: %s", new_weights)
                return new_weights

        except RuntimeError:
            raise
        except Exception:
            logger.exception("Failed to adjust weights")
            raise

    def get_current_weights(self) -> dict[str, float]:
        """Return the current scoring weights from the database.

        Returns:
            Mapping of dimension name to weight value.
        """
        try:
            with get_session() as session:
                return self._load_weights(session)
        except Exception:
            logger.exception("Failed to load current weights")
            raise

    def reset_weights(self) -> None:
        """Reset all dimension weights to the default value (1.0)."""
        try:
            with get_session() as session:
                defaults = {d: DEFAULT_WEIGHT for d in SCORE_DIMENSIONS}
                self._save_weights(session, defaults)
                logger.info("Weights reset to defaults")
        except Exception:
            logger.exception("Failed to reset weights")
            raise

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _load_weights(session) -> dict[str, float]:
        """Read all ScoringWeight rows into a dict."""
        rows = session.query(ScoringWeight).all()
        return {row.dimension: row.weight for row in rows}

    @staticmethod
    def _save_weights(session, weights: dict[str, float]) -> None:
        """Upsert weight values for every dimension."""
        now = datetime.now(timezone.utc)
        for dim, value in weights.items():
            row = (
                session.query(ScoringWeight)
                .filter(ScoringWeight.dimension == dim)
                .first()
            )
            if row is None:
                session.add(
                    ScoringWeight(dimension=dim, weight=value, updated_at=now)
                )
            else:
                row.weight = value
                row.updated_at = now
