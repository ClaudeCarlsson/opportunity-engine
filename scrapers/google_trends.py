"""Google Trends scraper using pytrends for validation signals."""

import logging
from datetime import datetime, timezone

from scrapers import register
from scrapers.base import BaseScraper, RawSignalData
from utils.rate_limiter import rate_limiter

import config

logger = logging.getLogger(__name__)

# Keyword groups to check interest for -- focused on tool/solution seeking
TREND_QUERIES = [
    "alternative to",
    "best tool for",
    "looking for software",
    "workflow automation",
    "no code tool",
]


@register("google_trends")
class GoogleTrendsScraper(BaseScraper):
    """Query Google Trends for search interest related to pain keywords.

    This scraper is primarily used for validation data, not primary signal
    discovery. It provides search volume trends that indicate growing pain.
    """

    def scrape(self) -> list[RawSignalData]:
        try:
            from pytrends.request import TrendReq
        except ImportError:
            self.logger.warning(
                "pytrends not installed. Skipping Google Trends scraper."
            )
            return []

        signals: list[RawSignalData] = []
        max_posts = config.MAX_POSTS_PER_SOURCE

        try:
            pytrends = TrendReq(hl="en-US", tz=360)
        except Exception:
            self.logger.exception("Failed to initialize pytrends client.")
            return []

        # Check interest for pain-adjacent search queries
        for query in TREND_QUERIES:
            if len(signals) >= max_posts:
                break

            try:
                rate_limiter.wait("google_trends")
                pytrends.build_payload([query], timeframe="today 3-m")

                # Get interest over time
                interest_df = pytrends.interest_over_time()
                if interest_df.empty:
                    continue

                # Calculate trend direction
                values = interest_df[query].tolist()
                if len(values) >= 4:
                    first_half_avg = sum(values[: len(values) // 2]) / (len(values) // 2)
                    second_half_avg = sum(values[len(values) // 2 :]) / (
                        len(values) - len(values) // 2
                    )
                    if first_half_avg > 0:
                        change_pct = (
                            (second_half_avg - first_half_avg) / first_half_avg
                        ) * 100
                    else:
                        change_pct = 0.0

                    trend_direction = "rising" if change_pct > 10 else (
                        "declining" if change_pct < -10 else "stable"
                    )
                else:
                    change_pct = 0.0
                    trend_direction = "insufficient_data"

                avg_interest = sum(values) / len(values) if values else 0
                peak_interest = max(values) if values else 0

                signals.append(
                    RawSignalData(
                        source="google_trends",
                        source_url=f"https://trends.google.com/trends/explore?q={query.replace(' ', '+')}",
                        title=f"Search trend: {query}",
                        body=(
                            f"Average interest: {avg_interest:.1f}/100. "
                            f"Peak: {peak_interest}. "
                            f"Trend: {trend_direction} ({change_pct:+.1f}% change). "
                            f"Data points: {len(values)} weeks."
                        ),
                        author="",
                        score=int(avg_interest),
                        comment_count=0,
                        created_at=datetime.now(timezone.utc),
                        tags=["trend", trend_direction],
                        metadata_json={
                            "query": query,
                            "avg_interest": round(avg_interest, 2),
                            "peak_interest": peak_interest,
                            "trend_direction": trend_direction,
                            "change_pct": round(change_pct, 2),
                            "data_points": len(values),
                        },
                    )
                )

                # Get related queries for additional signal
                try:
                    related = pytrends.related_queries()
                    if query in related and related[query].get("rising") is not None:
                        rising_df = related[query]["rising"]
                        if not rising_df.empty:
                            rising_queries = rising_df.head(5).to_dict("records")
                            for rq in rising_queries:
                                if len(signals) >= max_posts:
                                    break
                                rq_text = rq.get("query", "")
                                rq_value = rq.get("value", 0)

                                signals.append(
                                    RawSignalData(
                                        source="google_trends",
                                        source_url=f"https://trends.google.com/trends/explore?q={rq_text.replace(' ', '+')}",
                                        title=f"Rising query: {rq_text}",
                                        body=f"Rising search related to '{query}' with {rq_value}% growth.",
                                        author="",
                                        score=int(rq_value) if rq_value else 0,
                                        comment_count=0,
                                        created_at=datetime.now(timezone.utc),
                                        tags=["trend", "rising-query"],
                                        metadata_json={
                                            "parent_query": query,
                                            "growth_pct": rq_value,
                                        },
                                    )
                                )
                except Exception:
                    self.logger.debug("Failed to get related queries for %r", query)

            except Exception:
                self.logger.exception("Google Trends query failed for %r", query)

        self.logger.info(
            "Google Trends scraper found %d trend signals.", len(signals)
        )
        return signals[:max_posts]
