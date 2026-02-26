"""Phase 4: Deep validation of opportunities with competitor and trend data."""

import json
import logging
from datetime import datetime, timezone

import anthropic

import config
from analysis.prompts import VALIDATION_SYSTEM_PROMPT, VALIDATION_USER_PROMPT
from db.connection import get_session
from db.models import Opportunity
from utils.cost_tracker import CostTracker
from utils.web_fetcher import fetcher

logger = logging.getLogger(__name__)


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


class OpportunityValidator:
    """Validate opportunities with competitive intel, trends, and AI verdict."""

    def __init__(self, cost_tracker: CostTracker):
        self.cost_tracker = cost_tracker
        self.client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)

    def validate(self, opportunity: Opportunity) -> Opportunity:
        """Run full validation pipeline on a single opportunity.

        Steps:
        1. Search for existing competitors
        2. Check trend signals
        3. Estimate market via Claude
        4. Get comprehensive AI verdict

        The opportunity is updated in the DB and returned.
        """
        logger.info("Validating opportunity: %s", opportunity.title)

        self._search_competitors(opportunity)
        self._check_trends(opportunity)

        if self.cost_tracker.check_budget():
            self._estimate_market(opportunity)
            self._get_ai_verdict(opportunity)
        else:
            logger.warning("Budget exhausted, skipping AI validation steps")

        opportunity.validated_at = datetime.now(timezone.utc)
        opportunity.status = "validated"

        with get_session() as session:
            merged = session.merge(opportunity)
            session.flush()
            # Refresh attributes so caller sees updated state
            session.refresh(merged)
            opportunity = merged
            # Expunge so the object is usable outside the session
            session.expunge(opportunity)

        logger.info("Validation complete for: %s", opportunity.title)
        return opportunity

    def _search_competitors(self, opportunity: Opportunity) -> None:
        """Search the web for existing solutions in this space."""
        query = f"{opportunity.title} software tool alternative"
        search_url = "https://html.duckduckgo.com/html/"
        competitors: list[dict] = []

        try:
            response = fetcher.get(
                search_url,
                params={"q": query},
                domain="duckduckgo",
                use_cache=True,
                cache_max_age=86400,
            )
            # Parse search results from the response
            # DuckDuckGo HTML search returns result snippets
            text = response.text
            # Extract result titles and snippets with a simple heuristic
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(text, "html.parser")
            results = soup.select(".result__title, .result__a")
            snippets = soup.select(".result__snippet")

            for i, result in enumerate(results[:10]):
                link = result.get("href", "") if result.name == "a" else ""
                title_text = result.get_text(strip=True)
                snippet_text = (
                    snippets[i].get_text(strip=True)
                    if i < len(snippets)
                    else ""
                )
                if title_text:
                    competitors.append({
                        "name": title_text,
                        "url": link,
                        "snippet": snippet_text,
                    })

        except Exception as exc:
            logger.warning(
                "Competitor search failed for '%s': %s",
                opportunity.title,
                exc,
            )

        opportunity.competitor_details = competitors
        opportunity.competitor_count = len(competitors)
        logger.info(
            "Found %d potential competitors for '%s'",
            len(competitors),
            opportunity.title,
        )

    def _check_trends(self, opportunity: Opportunity) -> None:
        """Check Google Trends for interest signals.

        Uses pytrends if available, otherwise falls back to a simple
        heuristic based on signal count and intensity.
        """
        try:
            from pytrends.request import TrendReq

            pytrends = TrendReq(hl="en-US", tz=360)
            # Use short keywords for better trend matching
            keywords = opportunity.title.split()[:3]
            search_term = " ".join(keywords)
            pytrends.build_payload([search_term], timeframe="today 3-m")
            interest = pytrends.interest_over_time()

            if not interest.empty and search_term in interest.columns:
                values = interest[search_term].tolist()
                if len(values) >= 4:
                    first_quarter = sum(values[: len(values) // 4]) / max(
                        len(values) // 4, 1
                    )
                    last_quarter = sum(values[-len(values) // 4 :]) / max(
                        len(values) // 4, 1
                    )

                    if last_quarter > first_quarter * 1.2:
                        opportunity.trend_direction = "rising"
                    elif last_quarter < first_quarter * 0.8:
                        opportunity.trend_direction = "declining"
                    else:
                        opportunity.trend_direction = "stable"
                else:
                    opportunity.trend_direction = "insufficient_data"

                # Use max interest as a rough search volume proxy
                opportunity.search_volume = max(values) if values else 0
            else:
                opportunity.trend_direction = "no_data"

        except Exception as exc:
            logger.warning("Trend check failed for '%s': %s", opportunity.title, exc)
            # Fallback heuristic: use signal count and intensity
            if opportunity.signal_count and opportunity.signal_count >= 5:
                if (opportunity.avg_intensity or 0) >= 7.0:
                    opportunity.trend_direction = "likely_rising"
                else:
                    opportunity.trend_direction = "stable"
            else:
                opportunity.trend_direction = "unknown"

        logger.info(
            "Trend for '%s': %s",
            opportunity.title,
            opportunity.trend_direction,
        )

    def _estimate_market(self, opportunity: Opportunity) -> None:
        """Use Claude to estimate market size based on gathered data."""
        competitor_summary = "No competitor data available."
        if opportunity.competitor_details:
            names = [
                c.get("name", "unknown")
                for c in opportunity.competitor_details[:5]
            ]
            competitor_summary = f"Found competitors: {', '.join(names)}"

        trend_summary = f"Trend direction: {opportunity.trend_direction or 'unknown'}"
        if opportunity.search_volume:
            trend_summary += f", estimated search interest: {opportunity.search_volume}"

        user_prompt = VALIDATION_USER_PROMPT.format(
            opportunity_title=opportunity.title,
            opportunity_description=opportunity.description or "",
            pain_summary=opportunity.pain_summary or "",
            competitor_data=competitor_summary,
            trend_data=trend_summary,
        )

        try:
            response = self.client.messages.create(
                model=config.AI_MODEL,
                max_tokens=config.AI_MAX_TOKENS,
                system=VALIDATION_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_prompt}],
            )

            usage = response.usage
            self.cost_tracker.log_usage(
                model=config.AI_MODEL,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                purpose=f"validation_{opportunity.slug}",
            )

            raw_text = response.content[0].text
            parsed = _parse_json_response(raw_text)

            # Apply parsed results to opportunity
            if "search_volume_estimate" in parsed:
                opportunity.search_volume = parsed["search_volume_estimate"]
            if "revenue_signals" in parsed:
                opportunity.revenue_signals = parsed["revenue_signals"]

        except (json.JSONDecodeError, ValueError) as exc:
            logger.error(
                "Failed to parse market estimate for '%s': %s",
                opportunity.title,
                exc,
            )
        except anthropic.APIError as exc:
            logger.error(
                "Claude API error during market estimation for '%s': %s",
                opportunity.title,
                exc,
            )

    def _get_ai_verdict(self, opportunity: Opportunity) -> None:
        """Get a comprehensive AI verdict on the opportunity."""
        competitor_data = json.dumps(
            opportunity.competitor_details or [], indent=2
        )
        trend_data = (
            f"Direction: {opportunity.trend_direction or 'unknown'}, "
            f"Search volume: {opportunity.search_volume or 'unknown'}, "
            f"Signals: {opportunity.signal_count or 0}, "
            f"Avg intensity: {opportunity.avg_intensity or 0.0}"
        )

        user_prompt = VALIDATION_USER_PROMPT.format(
            opportunity_title=opportunity.title,
            opportunity_description=opportunity.description or "",
            pain_summary=opportunity.pain_summary or "",
            competitor_data=competitor_data,
            trend_data=trend_data,
        )

        try:
            response = self.client.messages.create(
                model=config.AI_MODEL,
                max_tokens=config.AI_MAX_TOKENS,
                system=VALIDATION_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_prompt}],
            )

            usage = response.usage
            self.cost_tracker.log_usage(
                model=config.AI_MODEL,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                purpose=f"ai_verdict_{opportunity.slug}",
            )

            raw_text = response.content[0].text
            parsed = _parse_json_response(raw_text)

            verdict = parsed.get("verdict", "unknown")
            reasoning = parsed.get("verdict_reasoning", "")
            opportunity.ai_verdict = f"{verdict}: {reasoning}"

            # Update revenue signals if not already set
            if not opportunity.revenue_signals and "revenue_signals" in parsed:
                opportunity.revenue_signals = parsed["revenue_signals"]

        except (json.JSONDecodeError, ValueError) as exc:
            logger.error(
                "Failed to parse AI verdict for '%s': %s",
                opportunity.title,
                exc,
            )
            opportunity.ai_verdict = "error: failed to parse verdict"
        except anthropic.APIError as exc:
            logger.error(
                "Claude API error during verdict for '%s': %s",
                opportunity.title,
                exc,
            )
            opportunity.ai_verdict = "error: API call failed"
