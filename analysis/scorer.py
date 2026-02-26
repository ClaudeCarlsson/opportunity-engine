"""Phase 5: Multi-dimensional scoring of validated opportunities."""

import json
import logging

import anthropic

import config
from analysis.prompts import SCORING_SYSTEM_PROMPT, SCORING_USER_PROMPT
from db.connection import get_session
from db.models import Opportunity, ScoringWeight
from utils.cost_tracker import CostTracker

logger = logging.getLogger(__name__)

# Default weights if DB is empty or unreachable
DEFAULT_WEIGHTS = {
    "pain": 1.0,
    "market": 1.0,
    "feasibility": 1.0,
    "timing": 1.0,
    "monetization": 1.0,
}


def _parse_json_response(text: str) -> dict:
    """Parse JSON from Claude's response, handling markdown fences."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        first_newline = cleaned.index("\n")
        cleaned = cleaned[first_newline + 1:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()
    return json.loads(cleaned)


def _clamp(value: float, low: float = 0.0, high: float = 10.0) -> float:
    """Clamp a value between low and high."""
    return max(low, min(high, value))


class OpportunityScorer:
    """Score opportunities across 5 dimensions with optional AI assistance."""

    def __init__(self, cost_tracker: CostTracker):
        self.cost_tracker = cost_tracker
        self.client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)

    def score(self, opportunity: Opportunity) -> Opportunity:
        """Score an opportunity across all dimensions and compute overall score.

        Attempts AI-assisted scoring if budget allows, otherwise falls back to
        heuristic-based scoring. Dimension scores are combined using weights
        from the ScoringWeight table.
        """
        logger.info("Scoring opportunity: %s", opportunity.title)

        if self.cost_tracker.check_budget():
            self._score_with_ai(opportunity)
        else:
            logger.info("Budget tight, using heuristic scoring")
            self._score_heuristic(opportunity)

        self._compute_overall(opportunity)
        opportunity.status = "scored"

        with get_session() as session:
            merged = session.merge(opportunity)
            session.flush()
            session.refresh(merged)
            opportunity = merged
            session.expunge(opportunity)

        logger.info(
            "Scored '%s': overall=%.2f (pain=%.1f market=%.1f feas=%.1f "
            "timing=%.1f monet=%.1f)",
            opportunity.title,
            opportunity.overall_score,
            opportunity.pain_score,
            opportunity.market_score,
            opportunity.feasibility_score,
            opportunity.timing_score,
            opportunity.monetization_score,
        )
        return opportunity

    def _score_with_ai(self, opportunity: Opportunity) -> None:
        """Use Claude for nuanced scoring of all dimensions."""
        opp_data = {
            "title": opportunity.title,
            "description": opportunity.description,
            "category": opportunity.category,
            "who": opportunity.who,
            "pain_summary": opportunity.pain_summary,
            "signal_count": opportunity.signal_count,
            "avg_intensity": opportunity.avg_intensity,
            "search_volume": opportunity.search_volume,
            "competitor_count": opportunity.competitor_count,
            "competitor_details": opportunity.competitor_details,
            "revenue_signals": opportunity.revenue_signals,
            "trend_direction": opportunity.trend_direction,
            "ai_verdict": opportunity.ai_verdict,
        }

        opportunity_json = json.dumps(opp_data, indent=2, default=str)
        user_prompt = SCORING_USER_PROMPT.format(opportunity_json=opportunity_json)

        try:
            response = self.client.messages.create(
                model=config.AI_MODEL,
                max_tokens=config.AI_MAX_TOKENS,
                system=SCORING_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_prompt}],
            )

            usage = response.usage
            self.cost_tracker.log_usage(
                model=config.AI_MODEL,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                purpose=f"scoring_{opportunity.slug}",
            )

            raw_text = response.content[0].text
            parsed = _parse_json_response(raw_text)

            opportunity.pain_score = _clamp(float(parsed.get("pain_score", 5.0)))
            opportunity.market_score = _clamp(float(parsed.get("market_score", 5.0)))
            opportunity.feasibility_score = _clamp(
                float(parsed.get("feasibility_score", 5.0))
            )
            opportunity.timing_score = _clamp(float(parsed.get("timing_score", 5.0)))
            opportunity.monetization_score = _clamp(
                float(parsed.get("monetization_score", 5.0))
            )

        except (json.JSONDecodeError, ValueError) as exc:
            logger.error(
                "Failed to parse AI scoring for '%s': %s, falling back to heuristic",
                opportunity.title,
                exc,
            )
            self._score_heuristic(opportunity)
        except anthropic.APIError as exc:
            logger.error(
                "Claude API error during scoring for '%s': %s, falling back to heuristic",
                opportunity.title,
                exc,
            )
            self._score_heuristic(opportunity)

    def _score_heuristic(self, opportunity: Opportunity) -> None:
        """Calculate dimension scores using rule-based heuristics."""
        # Pain score: based on signal count and average intensity
        signal_count = opportunity.signal_count or 0
        avg_intensity = opportunity.avg_intensity or 0.0

        count_factor = min(signal_count / 10.0, 1.0)  # Saturates at 10 signals
        opportunity.pain_score = _clamp(
            avg_intensity * 0.6 + count_factor * 10.0 * 0.4
        )

        # Market score: based on search volume and trend
        search_vol = opportunity.search_volume or 0
        trend = opportunity.trend_direction or "unknown"

        vol_score = min(search_vol / 10000.0, 1.0) * 10.0 if search_vol else 3.0
        trend_bonus = {
            "rising": 2.0,
            "likely_rising": 1.5,
            "stable": 0.0,
            "declining": -2.0,
            "unknown": 0.0,
            "no_data": 0.0,
            "insufficient_data": 0.0,
        }.get(trend, 0.0)

        competitor_count = opportunity.competitor_count or 0
        # Some competition is healthy; too much is bad
        comp_factor = 0.0
        if competitor_count == 0:
            comp_factor = -1.0  # No market?
        elif competitor_count <= 3:
            comp_factor = 1.0  # Validated but not crowded
        elif competitor_count <= 7:
            comp_factor = 0.0  # Moderate
        else:
            comp_factor = -1.5  # Crowded

        opportunity.market_score = _clamp(vol_score + trend_bonus + comp_factor)

        # Feasibility score: heuristic baseline, adjusted by category
        category_feasibility = {
            "developer_tools": 7.0,
            "automation": 7.5,
            "productivity": 7.0,
            "analytics": 6.0,
            "marketing": 6.5,
            "business_ops": 6.0,
            "communication": 5.5,
            "finance": 4.5,
            "education": 6.0,
            "infrastructure": 4.0,
            "security": 4.0,
            "ai_ml": 5.0,
            "other": 5.5,
        }
        opportunity.feasibility_score = _clamp(
            category_feasibility.get(opportunity.category or "other", 5.5)
        )

        # Timing score: trend momentum + competitor maturity
        timing_base = 5.0
        timing_base += trend_bonus * 0.5
        if competitor_count <= 2:
            timing_base += 1.0  # Early market
        opportunity.timing_score = _clamp(timing_base)

        # Monetization score: based on willingness to pay and revenue signals
        revenue_signals = opportunity.revenue_signals or []
        wtp_count = len(revenue_signals)
        monet_base = 4.0
        monet_base += min(wtp_count, 5) * 0.8
        if avg_intensity >= 7.0:
            monet_base += 1.0  # High pain = more willingness to pay
        opportunity.monetization_score = _clamp(monet_base)

    def _compute_overall(self, opportunity: Opportunity) -> None:
        """Compute weighted overall score from dimension scores."""
        weights = self._load_weights()

        scores = {
            "pain": opportunity.pain_score or 0.0,
            "market": opportunity.market_score or 0.0,
            "feasibility": opportunity.feasibility_score or 0.0,
            "timing": opportunity.timing_score or 0.0,
            "monetization": opportunity.monetization_score or 0.0,
        }

        total_weight = sum(weights.values())
        if total_weight == 0:
            opportunity.overall_score = 0.0
            return

        weighted_sum = sum(
            scores[dim] * weights.get(dim, 1.0) for dim in scores
        )
        opportunity.overall_score = round(weighted_sum / total_weight, 2)

    @staticmethod
    def _load_weights() -> dict[str, float]:
        """Load scoring weights from the DB, falling back to defaults."""
        try:
            with get_session() as session:
                rows = session.query(ScoringWeight).all()
                if rows:
                    return {row.dimension: row.weight for row in rows}
        except Exception as exc:
            logger.warning("Could not load scoring weights: %s", exc)

        return dict(DEFAULT_WEIGHTS)
