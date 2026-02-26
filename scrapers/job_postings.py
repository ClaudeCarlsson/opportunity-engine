"""Job postings scraper to identify tool/skill demand signals."""

import logging
import re
from datetime import datetime, timezone

from scrapers import register
from scrapers.base import BaseScraper, RawSignalData
from utils.rate_limiter import rate_limiter
from utils.text_cleaner import clean_html, contains_pain_keywords, truncate
from utils.web_fetcher import fetcher

import config

logger = logging.getLogger(__name__)

# Job search queries that indicate emerging tool demand or pain with current tools
JOB_SEARCH_QUERIES = [
    "automation engineer",
    "developer tools",
    "integration specialist",
    "workflow automation",
    "devops tooling",
    "no-code developer",
]

# Public job board RSS/API endpoints
# Using Hacker News "Who's Hiring" and GitHub Jobs-style sources
HN_WHOISHIRING_URL = "https://hn.algolia.com/api/v1/search"
REMOTEOK_URL = "https://remoteok.com/api"


@register("job_postings")
class JobPostingScraper(BaseScraper):
    """Scrape job postings to identify tool/skill demand and pain signals.

    High demand for specific tooling or integration skills often indicates
    that existing solutions are inadequate.
    """

    def scrape(self) -> list[RawSignalData]:
        signals: list[RawSignalData] = []
        max_posts = config.MAX_POSTS_PER_SOURCE
        keywords = config.PAIN_KEYWORDS

        # Source 1: HN "Who is Hiring" threads
        signals.extend(self._scrape_hn_hiring(keywords, max_posts))

        # Source 2: RemoteOK API (public, no auth)
        if len(signals) < max_posts:
            signals.extend(
                self._scrape_remoteok(keywords, max_posts - len(signals))
            )

        self.logger.info("Job postings scraper found %d demand signals.", len(signals))
        return signals[:max_posts]

    def _scrape_hn_hiring(
        self, keywords: list[str], limit: int
    ) -> list[RawSignalData]:
        """Search HN 'Who is Hiring' threads for tool demand signals."""
        results: list[RawSignalData] = []

        for query in JOB_SEARCH_QUERIES[:4]:
            if len(results) >= limit:
                break

            try:
                rate_limiter.wait("hn")
                params = {
                    "query": query,
                    "tags": "comment,story_ask_hn",
                    "hitsPerPage": 15,
                }
                resp = fetcher.get(
                    HN_WHOISHIRING_URL, params=params, domain="hn", use_cache=True
                )
                data = resp.json()

                for hit in data.get("hits", []):
                    if len(results) >= limit:
                        break

                    comment_text = clean_html(hit.get("comment_text") or "")
                    story_title = hit.get("story_title") or ""

                    # Only include if from a hiring thread and contains relevant signals
                    if "hiring" not in story_title.lower() and "who is" not in story_title.lower():
                        continue

                    # Extract tool mentions and pain indicators
                    tool_mentions = self._extract_tool_mentions(comment_text)

                    if not tool_mentions and not contains_pain_keywords(
                        comment_text, keywords
                    ):
                        continue

                    story_id = hit.get("objectID", "")
                    results.append(
                        RawSignalData(
                            source="job_postings",
                            source_url=f"https://news.ycombinator.com/item?id={story_id}",
                            title=f"HN Hiring: {query}",
                            body=truncate(comment_text),
                            author=hit.get("author", ""),
                            score=int(hit.get("points") or 0),
                            comment_count=0,
                            created_at=datetime.now(timezone.utc),
                            tags=["hn-hiring", query.replace(" ", "-")],
                            metadata_json={
                                "search_query": query,
                                "story_title": story_title,
                                "tool_mentions": tool_mentions,
                            },
                        )
                    )

            except Exception:
                self.logger.exception(
                    "HN hiring search failed for query=%r", query
                )

        return results

    def _scrape_remoteok(
        self, keywords: list[str], limit: int
    ) -> list[RawSignalData]:
        """Scrape RemoteOK API for job listings with demand signals."""
        results: list[RawSignalData] = []

        try:
            rate_limiter.wait("remoteok")
            resp = fetcher.get(REMOTEOK_URL, domain="remoteok", use_cache=True)
            try:
                data = resp.json()
            except Exception:
                self.logger.warning("RemoteOK returned non-JSON response.")
                return results

            if not isinstance(data, list):
                return results

            for job in data:
                if len(results) >= limit:
                    break

                if isinstance(job, dict) and job.get("position"):
                    position = job.get("position", "")
                    description = clean_html(job.get("description", ""))
                    company = job.get("company", "")
                    combined = f"{position} {description}"

                    # Look for tool demand or pain signals
                    tool_mentions = self._extract_tool_mentions(combined)
                    has_pain = contains_pain_keywords(combined, keywords)

                    if not tool_mentions and not has_pain:
                        continue

                    job_url = job.get("url", "")
                    if not job_url and job.get("slug"):
                        job_url = f"https://remoteok.com/remote-jobs/{job['slug']}"

                    job_tags = job.get("tags", [])
                    if isinstance(job_tags, str):
                        job_tags = [t.strip() for t in job_tags.split(",")]

                    results.append(
                        RawSignalData(
                            source="job_postings",
                            source_url=job_url,
                            title=f"{position} at {company}",
                            body=truncate(description),
                            author=company,
                            score=0,
                            comment_count=0,
                            created_at=datetime.now(timezone.utc),
                            tags=job_tags[:10] if isinstance(job_tags, list) else [],
                            metadata_json={
                                "company": company,
                                "position": position,
                                "tool_mentions": tool_mentions,
                                "source_board": "remoteok",
                            },
                        )
                    )

        except Exception:
            self.logger.exception("RemoteOK scrape failed.")

        return results

    @staticmethod
    def _extract_tool_mentions(text: str) -> list[str]:
        """Extract mentions of tools, frameworks, and platforms from text."""
        if not text:
            return []

        # Common tool/platform patterns
        tool_patterns = [
            r"\b(Zapier|Make|n8n|Integromat)\b",
            r"\b(Jira|Asana|Trello|Linear|Notion)\b",
            r"\b(Slack|Discord|Teams)\b",
            r"\b(AWS|GCP|Azure|Vercel|Netlify)\b",
            r"\b(Terraform|Ansible|Puppet|Chef)\b",
            r"\b(Docker|Kubernetes|K8s)\b",
            r"\b(Datadog|Grafana|PagerDuty|Sentry)\b",
            r"\b(Stripe|Paddle|Lemon Squeezy)\b",
        ]

        mentions = set()
        for pattern in tool_patterns:
            found = re.findall(pattern, text, re.IGNORECASE)
            mentions.update(f.strip() for f in found if f.strip())

        return sorted(mentions)
