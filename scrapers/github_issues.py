"""GitHub Issues scraper using the GitHub Search API."""

import logging
from datetime import datetime, timezone

import config
from scrapers import register
from scrapers.base import BaseScraper, RawSignalData
from utils.rate_limiter import rate_limiter
from utils.text_cleaner import clean_html, contains_pain_keywords, truncate
from utils.web_fetcher import fetcher

logger = logging.getLogger(__name__)

GITHUB_SEARCH_URL = "https://api.github.com/search/issues"
ISSUE_LABELS = ["bug", "feature-request", "enhancement", "help wanted"]


@register("github")
class GitHubIssuesScraper(BaseScraper):
    """Scrape GitHub issues for pain signals in bug reports and feature requests."""

    def _build_headers(self) -> dict[str, str]:
        headers = {"Accept": "application/vnd.github+json"}
        if config.GITHUB_TOKEN:
            headers["Authorization"] = f"Bearer {config.GITHUB_TOKEN}"
        return headers

    def scrape(self) -> list[RawSignalData]:
        signals: list[RawSignalData] = []
        max_posts = config.MAX_POSTS_PER_SOURCE
        keywords = config.PAIN_KEYWORDS
        headers = self._build_headers()

        if not config.GITHUB_TOKEN:
            self.logger.warning(
                "GITHUB_TOKEN not set. Requests will be heavily rate-limited. "
                "Set GITHUB_TOKEN for better results."
            )

        # Search for issues matching pain keywords with relevant labels
        for label in ISSUE_LABELS:
            if len(signals) >= max_posts:
                break

            # Combine a subset of pain keywords into queries to minimize API calls
            keyword_batches = [
                keywords[i : i + 3] for i in range(0, min(len(keywords), 9), 3)
            ]

            for batch in keyword_batches:
                if len(signals) >= max_posts:
                    break

                query_terms = " OR ".join(f'"{kw}"' for kw in batch)
                query = f"{query_terms} label:{label} is:issue is:open"

                try:
                    rate_limiter.wait("github")
                    params = {
                        "q": query,
                        "sort": "reactions",
                        "order": "desc",
                        "per_page": 30,
                    }

                    resp = fetcher.get(
                        GITHUB_SEARCH_URL,
                        params=params,
                        domain="github",
                        use_cache=True,
                    )

                    # GitHub API may return non-JSON on rate limit
                    try:
                        data = resp.json()
                    except Exception:
                        self.logger.warning("GitHub returned non-JSON response.")
                        continue

                    if "items" not in data:
                        self.logger.warning(
                            "GitHub search returned no items. Message: %s",
                            data.get("message", "unknown"),
                        )
                        continue

                    for item in data["items"]:
                        if len(signals) >= max_posts:
                            break

                        title = item.get("title", "")
                        body_raw = item.get("body") or ""
                        body = clean_html(body_raw)
                        combined = f"{title} {body}"

                        if not contains_pain_keywords(combined, keywords):
                            continue

                        created_str = item.get("created_at", "")
                        created_at = None
                        if created_str:
                            try:
                                created_at = datetime.fromisoformat(
                                    created_str.replace("Z", "+00:00")
                                )
                            except (ValueError, TypeError):
                                created_at = datetime.now(timezone.utc)

                        issue_labels = [
                            lbl.get("name", "") for lbl in item.get("labels", [])
                        ]
                        reactions = item.get("reactions", {})
                        reaction_total = reactions.get("total_count", 0)

                        repo_url = item.get("repository_url", "")
                        repo_name = "/".join(repo_url.rsplit("/", 2)[-2:]) if repo_url else ""

                        signals.append(
                            RawSignalData(
                                source="github",
                                source_url=item.get("html_url", ""),
                                title=title,
                                body=truncate(body),
                                author=item.get("user", {}).get("login", ""),
                                score=reaction_total,
                                comment_count=int(item.get("comments", 0)),
                                created_at=created_at,
                                tags=issue_labels,
                                metadata_json={
                                    "repo": repo_name,
                                    "state": item.get("state"),
                                    "reactions": reactions,
                                    "search_label": label,
                                },
                            )
                        )

                except Exception:
                    self.logger.exception(
                        "GitHub search failed for label=%r batch=%r", label, batch
                    )

        # Deduplicate by source_url
        seen: set[str] = set()
        unique: list[RawSignalData] = []
        for s in signals:
            if s.source_url and s.source_url not in seen:
                seen.add(s.source_url)
                unique.append(s)

        self.logger.info("GitHub scraper found %d unique pain signals.", len(unique))
        return unique[:max_posts]
