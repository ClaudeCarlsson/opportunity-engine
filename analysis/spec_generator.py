"""Phase 6: Build spec generation for high-scoring opportunities."""

import json
import logging

import anthropic

import config
from analysis.prompts import SPEC_SYSTEM_PROMPT, SPEC_USER_PROMPT
from db.connection import get_session
from db.models import Opportunity
from utils.cost_tracker import CostTracker

logger = logging.getLogger(__name__)

MINIMUM_SCORE_THRESHOLD = 7.0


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


class SpecGenerator:
    """Generate detailed build specs for top-scoring opportunities."""

    def __init__(self, cost_tracker: CostTracker):
        self.cost_tracker = cost_tracker
        self.client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)

    def generate(self, opportunity: Opportunity) -> Opportunity:
        """Generate a build spec for an opportunity if it meets the score threshold.

        Only opportunities with overall_score >= 7.0 get a spec. The spec is
        stored as JSON in opportunity.build_spec and persisted to the DB.
        """
        if (opportunity.overall_score or 0.0) < MINIMUM_SCORE_THRESHOLD:
            logger.info(
                "Skipping spec for '%s': score %.2f < %.1f threshold",
                opportunity.title,
                opportunity.overall_score or 0.0,
                MINIMUM_SCORE_THRESHOLD,
            )
            return opportunity

        if not self.cost_tracker.check_budget():
            logger.warning(
                "Budget exhausted, skipping spec generation for '%s'",
                opportunity.title,
            )
            return opportunity

        logger.info("Generating build spec for: %s", opportunity.title)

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
            "scores": {
                "pain": opportunity.pain_score,
                "market": opportunity.market_score,
                "feasibility": opportunity.feasibility_score,
                "timing": opportunity.timing_score,
                "monetization": opportunity.monetization_score,
                "overall": opportunity.overall_score,
            },
        }

        opportunity_json = json.dumps(opp_data, indent=2, default=str)
        user_prompt = SPEC_USER_PROMPT.format(opportunity_json=opportunity_json)

        try:
            response = self.client.messages.create(
                model=config.AI_MODEL,
                max_tokens=config.AI_MAX_TOKENS,
                system=SPEC_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_prompt}],
            )

            usage = response.usage
            self.cost_tracker.log_usage(
                model=config.AI_MODEL,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                purpose=f"spec_{opportunity.slug}",
            )

            raw_text = response.content[0].text
            spec = _parse_json_response(raw_text)

            # Validate that the spec has the expected top-level keys
            expected_keys = {
                "product_name",
                "tagline",
                "target_audience",
                "core_features",
                "tech_stack",
                "mvp_scope",
                "monetization_strategy",
                "estimated_timeline",
                "key_risks",
            }
            missing_keys = expected_keys - set(spec.keys())
            if missing_keys:
                logger.warning(
                    "Spec for '%s' missing keys: %s",
                    opportunity.title,
                    missing_keys,
                )

            opportunity.build_spec = spec
            opportunity.status = "spec_generated"

        except (json.JSONDecodeError, ValueError) as exc:
            logger.error(
                "Failed to parse build spec for '%s': %s",
                opportunity.title,
                exc,
            )
            opportunity.build_spec = {"error": f"Parse failure: {exc}"}
        except anthropic.APIError as exc:
            logger.error(
                "Claude API error during spec generation for '%s': %s",
                opportunity.title,
                exc,
            )
            opportunity.build_spec = {"error": f"API failure: {exc}"}

        with get_session() as session:
            merged = session.merge(opportunity)
            session.flush()
            session.refresh(merged)
            opportunity = merged
            session.expunge(opportunity)

        logger.info("Spec generation complete for: %s", opportunity.title)
        return opportunity
