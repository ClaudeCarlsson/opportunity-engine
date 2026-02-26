"""Stack Overflow scraper using the Stack Exchange API v2.3."""

import logging
from datetime import datetime, timezone

import config
from scrapers import register
from scrapers.base import BaseScraper, RawSignalData
from utils.rate_limiter import rate_limiter
from utils.text_cleaner import clean_html, contains_pain_keywords, truncate
from utils.web_fetcher import fetcher

logger = logging.getLogger(__name__)

SE_API_BASE = "https://api.stackexchange.com/2.3"


@register("stackoverflow")
class StackOverflowScraper(BaseScraper):
    """Scrape Stack Overflow questions that indicate pain or unmet needs."""

    def scrape(self) -> list[RawSignalData]:
        signals: list[RawSignalData] = []
        max_posts = config.MAX_POSTS_PER_SOURCE
        so_tags = config.SO_TAGS

        # Search by each tag
        for tag in so_tags:
            if len(signals) >= max_posts:
                break

            try:
                rate_limiter.wait("stackoverflow")
                params = {
                    "order": "desc",
                    "sort": "activity",
                    "tagged": tag,
                    "site": "stackoverflow",
                    "filter": "withbody",
                    "pagesize": 30,
                    "page": 1,
                }
                resp = fetcher.get(
                    f"{SE_API_BASE}/search/advanced",
                    params=params,
                    domain="stackoverflow",
                    use_cache=True,
                )
                data = resp.json()

                for item in data.get("items", []):
                    if len(signals) >= max_posts:
                        break

                    title = item.get("title", "")
                    body_html = item.get("body", "")
                    body = clean_html(body_html)
                    combined = f"{title} {body}"

                    if not contains_pain_keywords(combined, config.PAIN_KEYWORDS):
                        continue

                    created_epoch = item.get("creation_date", 0)
                    created_at = datetime.fromtimestamp(created_epoch, tz=timezone.utc)

                    owner = item.get("owner", {})
                    question_tags = item.get("tags", [])

                    signals.append(
                        RawSignalData(
                            source="stackoverflow",
                            source_url=item.get("link", ""),
                            title=clean_html(title),
                            body=truncate(body),
                            author=owner.get("display_name", ""),
                            score=int(item.get("score", 0)),
                            comment_count=int(item.get("answer_count", 0)),
                            created_at=created_at,
                            tags=question_tags,
                            metadata_json={
                                "question_id": item.get("question_id"),
                                "view_count": item.get("view_count", 0),
                                "is_answered": item.get("is_answered", False),
                                "accepted_answer_id": item.get("accepted_answer_id"),
                            },
                        )
                    )

                # Respect API quota
                quota_remaining = data.get("quota_remaining", 0)
                if quota_remaining < 10:
                    self.logger.warning(
                        "Stack Exchange API quota low: %d remaining. Stopping.",
                        quota_remaining,
                    )
                    break

            except Exception:
                self.logger.exception("SO search failed for tag=%r", tag)

        # Also search directly for pain keywords
        for keyword in config.PAIN_KEYWORDS[:5]:
            if len(signals) >= max_posts:
                break

            try:
                rate_limiter.wait("stackoverflow")
                params = {
                    "order": "desc",
                    "sort": "relevance",
                    "q": keyword,
                    "site": "stackoverflow",
                    "filter": "withbody",
                    "pagesize": 10,
                    "page": 1,
                }
                resp = fetcher.get(
                    f"{SE_API_BASE}/search/advanced",
                    params=params,
                    domain="stackoverflow",
                    use_cache=True,
                )
                data = resp.json()

                for item in data.get("items", []):
                    if len(signals) >= max_posts:
                        break

                    title = item.get("title", "")
                    body_html = item.get("body", "")
                    body = clean_html(body_html)

                    created_epoch = item.get("creation_date", 0)
                    created_at = datetime.fromtimestamp(created_epoch, tz=timezone.utc)
                    owner = item.get("owner", {})

                    signals.append(
                        RawSignalData(
                            source="stackoverflow",
                            source_url=item.get("link", ""),
                            title=clean_html(title),
                            body=truncate(body),
                            author=owner.get("display_name", ""),
                            score=int(item.get("score", 0)),
                            comment_count=int(item.get("answer_count", 0)),
                            created_at=created_at,
                            tags=item.get("tags", []),
                            metadata_json={
                                "question_id": item.get("question_id"),
                                "view_count": item.get("view_count", 0),
                                "is_answered": item.get("is_answered", False),
                                "search_keyword": keyword,
                            },
                        )
                    )

            except Exception:
                self.logger.exception("SO keyword search failed for %r", keyword)

        # Deduplicate by source_url
        seen: set[str] = set()
        unique: list[RawSignalData] = []
        for s in signals:
            if s.source_url and s.source_url not in seen:
                seen.add(s.source_url)
                unique.append(s)

        self.logger.info("StackOverflow scraper found %d unique pain signals.", len(unique))
        return unique[:max_posts]
