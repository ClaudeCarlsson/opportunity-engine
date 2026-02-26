"""Phase 3: Cluster extracted pains into product opportunities using Claude."""

import json
import logging
import re

import anthropic

import config
from analysis.prompts import CLUSTERING_SYSTEM_PROMPT, CLUSTERING_USER_PROMPT
from db.connection import get_session
from db.models import ExtractedPain, Opportunity
from utils.cost_tracker import CostTracker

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


def _slugify(text: str) -> str:
    """Convert text to a URL-friendly slug."""
    slug = text.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s_]+", "-", slug)
    slug = re.sub(r"-+", "-", slug)
    return slug.strip("-")[:256]


class OpportunityClusterer:
    """Group related pains into coherent product opportunities."""

    def __init__(self, cost_tracker: CostTracker):
        self.cost_tracker = cost_tracker
        self.client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)

    def cluster(self, pains: list[ExtractedPain]) -> list[Opportunity]:
        """Cluster a list of ExtractedPain into Opportunity objects.

        Each opportunity is persisted to the DB and its constituent
        ExtractedPain records are linked via opportunity_id.
        """
        if not pains:
            logger.info("No pains to cluster")
            return []

        if not self.cost_tracker.check_budget():
            logger.warning("Budget exhausted, skipping clustering")
            return []

        pains_text = self._format_pains(pains)
        user_prompt = CLUSTERING_USER_PROMPT.format(pains_batch=pains_text)

        try:
            response = self.client.messages.create(
                model=config.AI_MODEL,
                max_tokens=config.AI_MAX_TOKENS,
                system=CLUSTERING_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_prompt}],
            )
        except anthropic.APIError as exc:
            logger.error("Claude API error during clustering: %s", exc)
            return []

        usage = response.usage
        self.cost_tracker.log_usage(
            model=config.AI_MODEL,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            purpose="clustering",
        )

        raw_text = response.content[0].text
        try:
            parsed = _parse_json_response(raw_text)
        except (json.JSONDecodeError, ValueError) as exc:
            logger.error("Failed to parse clustering response: %s", exc)
            return []

        clusters = parsed.get("clusters", [])
        opportunities: list[Opportunity] = []

        with get_session() as session:
            for cluster in clusters:
                title = cluster.get("title", "Untitled Opportunity")
                pain_indices = cluster.get("pain_indices", [])

                # Compute aggregate stats from constituent pains
                linked_pains = [
                    pains[i] for i in pain_indices
                    if 0 <= i < len(pains)
                ]
                signal_count = len(linked_pains)
                avg_intensity = 0.0
                if linked_pains:
                    intensities = [
                        p.intensity for p in linked_pains
                        if p.intensity is not None
                    ]
                    avg_intensity = (
                        sum(intensities) / len(intensities) if intensities else 0.0
                    )

                slug = _slugify(title)

                # Ensure slug uniqueness within this batch
                existing_slugs = {o.slug for o in opportunities}
                base_slug = slug
                counter = 2
                while slug in existing_slugs:
                    slug = f"{base_slug}-{counter}"
                    counter += 1

                opp = Opportunity(
                    title=title,
                    slug=slug,
                    description=cluster.get("description", ""),
                    category=cluster.get("category", "other"),
                    who=cluster.get("who", ""),
                    pain_summary=cluster.get("pain_summary", ""),
                    signal_count=signal_count,
                    avg_intensity=round(avg_intensity, 2),
                    status="clustered",
                )
                session.add(opp)
                # Flush to get the opp.id assigned
                session.flush()

                # Link pains to this opportunity
                for pain in linked_pains:
                    merged_pain = session.merge(pain)
                    merged_pain.opportunity_id = opp.id

                opportunities.append(opp)

            logger.info("Clustering complete: %d opportunities", len(opportunities))

        return opportunities

    @staticmethod
    def _format_pains(pains: list[ExtractedPain]) -> str:
        """Format pains into indexed text for the clustering prompt."""
        parts: list[str] = []
        for idx, pain in enumerate(pains):
            parts.append(
                f"[Pain {idx}]\n"
                f"  Description: {pain.pain_description}\n"
                f"  Who: {pain.who}\n"
                f"  What's broken: {pain.what_broken}\n"
                f"  Workaround: {pain.current_workaround}\n"
                f"  Intensity: {pain.intensity}\n"
                f"  Frequency: {pain.frequency_indicator}\n"
                f"  Willingness to pay: {pain.willingness_to_pay}\n"
            )
        return "\n".join(parts)
