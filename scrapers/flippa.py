"""Flippa scraper for SaaS revenue signals and market validation."""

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

FLIPPA_BASE = "https://flippa.com"

# Flippa SaaS listing pages to scrape
FLIPPA_PATHS = [
    "/search?filter[property_type]=established_website&filter[sitetype]=saas&sort_alias=most_active",
    "/search?filter[property_type]=established_website&filter[sitetype]=saas&sort_alias=highest_price",
]


@register("flippa")
class FlippaScraper(BaseScraper):
    """Scrape Flippa for SaaS revenue signals and market validation data.

    Active SaaS listings on Flippa reveal proven markets with paying customers.
    This data helps validate whether a pain point has monetization potential.
    """

    def scrape(self) -> list[RawSignalData]:
        signals: list[RawSignalData] = []
        max_posts = config.MAX_POSTS_PER_SOURCE

        try:
            from bs4 import BeautifulSoup
        except ImportError:
            self.logger.warning(
                "beautifulsoup4 not installed. Skipping Flippa scraper."
            )
            return []

        for search_path in FLIPPA_PATHS:
            if len(signals) >= max_posts:
                break

            search_url = f"{FLIPPA_BASE}{search_path}"
            try:
                rate_limiter.wait("flippa")
                html = fetcher.get_html(search_url, domain="flippa")
                soup = BeautifulSoup(html, "html.parser")

                # Find listing cards/links
                listing_links = set()
                for a_tag in soup.find_all("a", href=True):
                    href = a_tag["href"]
                    # Flippa listing URLs look like /website/12345 or similar
                    if re.search(r"/(website|app|saas)/\d+", href):
                        full_url = href if href.startswith("http") else f"{FLIPPA_BASE}{href}"
                        listing_links.add(full_url)

                for listing_url in list(listing_links)[:15]:
                    if len(signals) >= max_posts:
                        break

                    try:
                        rate_limiter.wait("flippa")
                        listing_html = fetcher.get_html(listing_url, domain="flippa")
                        listing_soup = BeautifulSoup(listing_html, "html.parser")

                        # Extract listing title
                        title = ""
                        h1 = listing_soup.find("h1")
                        if h1:
                            title = h1.get_text(strip=True)

                        # Extract description
                        description = ""
                        desc_el = listing_soup.find(
                            "div",
                            {"class": lambda c: c and "description" in str(c).lower()},
                        )
                        if desc_el:
                            description = desc_el.get_text(separator=" ", strip=True)

                        if not description:
                            # Fallback to meta description
                            meta = listing_soup.find(
                                "meta", attrs={"name": "description"}
                            )
                            if meta:
                                description = meta.get("content", "")

                        # Extract revenue/financial data from the page
                        revenue_data = self._extract_financials(listing_soup)

                        # Extract category/niche info
                        category = ""
                        for el in listing_soup.find_all(
                            ["span", "a"],
                            string=lambda t: t and ("SaaS" in t or "Software" in t),
                        ):
                            category = el.get_text(strip=True)
                            break

                        body_text = description
                        if revenue_data:
                            body_text += f"\n\nFinancials: {revenue_data}"

                        if not title and not description:
                            continue

                        signals.append(
                            RawSignalData(
                                source="flippa",
                                source_url=listing_url,
                                title=title,
                                body=truncate(body_text),
                                author="",
                                score=0,
                                comment_count=0,
                                created_at=datetime.now(timezone.utc),
                                tags=["flippa", "saas-listing", "revenue-signal"],
                                metadata_json={
                                    "revenue_data": revenue_data,
                                    "category": category,
                                    "search_path": search_path,
                                },
                            )
                        )

                    except Exception:
                        self.logger.debug(
                            "Failed to scrape Flippa listing: %s", listing_url
                        )

            except Exception:
                self.logger.exception("Failed to scrape Flippa search: %s", search_url)

        self.logger.info("Flippa scraper found %d revenue signals.", len(signals))
        return signals[:max_posts]

    @staticmethod
    def _extract_financials(soup) -> dict:
        """Extract financial data (revenue, profit, price) from a listing page."""
        financials = {}
        text = soup.get_text()

        # Look for common financial patterns
        revenue_match = re.search(
            r"(?:monthly revenue|MRR)[:\s]*\$?([\d,]+)", text, re.IGNORECASE
        )
        if revenue_match:
            financials["monthly_revenue"] = revenue_match.group(1)

        profit_match = re.search(
            r"(?:monthly profit|net profit)[:\s]*\$?([\d,]+)", text, re.IGNORECASE
        )
        if profit_match:
            financials["monthly_profit"] = profit_match.group(1)

        price_match = re.search(
            r"(?:asking price|buy now|price)[:\s]*\$?([\d,]+)", text, re.IGNORECASE
        )
        if price_match:
            financials["asking_price"] = price_match.group(1)

        users_match = re.search(
            r"(?:users|customers|subscribers)[:\s]*([\d,]+)", text, re.IGNORECASE
        )
        if users_match:
            financials["user_count"] = users_match.group(1)

        return financials
