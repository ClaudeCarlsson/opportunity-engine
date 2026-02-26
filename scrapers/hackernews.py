"""Hacker News scraper using the Algolia HN Search API."""

import logging
from datetime import datetime, timezone

import config
from scrapers import register
from scrapers.base import BaseScraper, RawSignalData
from utils.rate_limiter import rate_limiter
from utils.text_cleaner import clean_html, contains_pain_keywords, truncate
from utils.web_fetcher import fetcher

logger = logging.getLogger(__name__)

HN_ALGOLIA_URL = "https://hn.algolia.com/api/v1/search"


@register("hackernews")
class HackerNewsScraper(BaseScraper):
    """Scrape Hacker News for pain signals via the Algolia API."""

    def scrape(self) -> list[RawSignalData]:
        signals: list[RawSignalData] = []
        keywords = config.PAIN_KEYWORDS
        max_posts = config.MAX_POSTS_PER_SOURCE
        search_tags = config.HN_SEARCH_TAGS  # ["ask_hn", "show_hn"]

        for keyword in keywords:
            if len(signals) >= max_posts:
                break

            for tag in search_tags:
                if len(signals) >= max_posts:
                    break

                try:
                    rate_limiter.wait("hn")
                    params = {
                        "query": keyword,
                        "tags": tag,
                        "hitsPerPage": 20,
                        "numericFilters": "points>5",
                    }
                    resp = fetcher.get(
                        HN_ALGOLIA_URL, params=params, domain="hn", use_cache=True
                    )
                    data = resp.json()

                    for hit in data.get("hits", []):
                        if len(signals) >= max_posts:
                            break

                        title = hit.get("title") or ""
                        story_text = clean_html(hit.get("story_text") or "")
                        comment_text = clean_html(hit.get("comment_text") or "")
                        combined = f"{title} {story_text} {comment_text}"

                        if not contains_pain_keywords(combined, keywords):
                            continue

                        story_id = hit.get("objectID", "")
                        source_url = f"https://news.ycombinator.com/item?id={story_id}"

                        created_str = hit.get("created_at")
                        created_at = None
                        if created_str:
                            try:
                                created_at = datetime.fromisoformat(
                                    created_str.replace("Z", "+00:00")
                                )
                            except (ValueError, TypeError):
                                created_at = datetime.now(timezone.utc)

                        signals.append(
                            RawSignalData(
                                source="hackernews",
                                source_url=source_url,
                                title=title,
                                body=truncate(story_text or comment_text),
                                author=hit.get("author", ""),
                                score=int(hit.get("points") or 0),
                                comment_count=int(hit.get("num_comments") or 0),
                                created_at=created_at,
                                tags=[tag, keyword],
                                metadata_json={
                                    "hn_type": tag,
                                    "story_id": story_id,
                                    "url": hit.get("url", ""),
                                },
                            )
                        )

                except Exception:
                    self.logger.exception(
                        "HN search failed for keyword=%r tag=%r", keyword, tag
                    )

        # Deduplicate by source_url
        seen: set[str] = set()
        unique: list[RawSignalData] = []
        for s in signals:
            if s.source_url not in seen:
                seen.add(s.source_url)
                unique.append(s)

        self.logger.info("HackerNews scraper found %d unique pain signals.", len(unique))
        return unique[:max_posts]
