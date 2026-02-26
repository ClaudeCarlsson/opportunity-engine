"""G2 review scraper for negative software reviews."""

import logging
from datetime import datetime, timezone

from scrapers import register
from scrapers.base import BaseScraper, RawSignalData
from utils.rate_limiter import rate_limiter
from utils.text_cleaner import clean_html, contains_pain_keywords, truncate
from utils.web_fetcher import fetcher

import config

logger = logging.getLogger(__name__)

G2_BASE = "https://www.g2.com"

# Software categories most relevant to SaaS opportunity discovery
G2_CATEGORY_PATHS = [
    "/categories/project-management",
    "/categories/crm",
    "/categories/marketing-automation",
    "/categories/help-desk",
    "/categories/accounting",
    "/categories/hr-management",
]


@register("g2")
class G2ReviewScraper(BaseScraper):
    """Scrape G2 for negative reviews that indicate pain points and unmet needs."""

    def scrape(self) -> list[RawSignalData]:
        signals: list[RawSignalData] = []
        max_posts = config.MAX_POSTS_PER_SOURCE
        keywords = config.PAIN_KEYWORDS

        try:
            from bs4 import BeautifulSoup
        except ImportError:
            self.logger.warning("beautifulsoup4 not installed. Skipping G2 scraper.")
            return []

        for category_path in G2_CATEGORY_PATHS:
            if len(signals) >= max_posts:
                break

            category_url = f"{G2_BASE}{category_path}"
            try:
                rate_limiter.wait("g2")
                html = fetcher.get_html(category_url, domain="g2")
                soup = BeautifulSoup(html, "html.parser")

                # Find product links on the category page
                product_links = set()
                for a_tag in soup.find_all("a", href=True):
                    href = a_tag["href"]
                    if "/products/" in href and "/reviews" not in href:
                        if href.startswith("/"):
                            href = f"{G2_BASE}{href}"
                        product_links.add(href)

                for product_url in list(product_links)[:10]:
                    if len(signals) >= max_posts:
                        break

                    # Go to the reviews page
                    reviews_url = product_url.rstrip("/") + "/reviews"
                    try:
                        rate_limiter.wait("g2")
                        reviews_html = fetcher.get_html(reviews_url, domain="g2")
                        reviews_soup = BeautifulSoup(reviews_html, "html.parser")

                        product_name = ""
                        h1 = reviews_soup.find("h1")
                        if h1:
                            product_name = h1.get_text(strip=True)

                        # Extract review blocks -- look for "What do you dislike" sections
                        dislike_reviews = []
                        for heading in reviews_soup.find_all(
                            ["h3", "h4", "strong", "b"],
                            string=lambda t: t and "dislike" in t.lower(),
                        ):
                            # Get the next sibling or parent's next text
                            review_text = ""
                            next_el = heading.find_next(["p", "div", "span"])
                            if next_el:
                                review_text = next_el.get_text(strip=True)
                            if review_text and len(review_text) > 20:
                                dislike_reviews.append(review_text)

                        # Also look broadly for pain keywords in review content
                        review_divs = reviews_soup.find_all(
                            "div", {"class": lambda c: c and "review" in str(c).lower()}
                        )
                        for div in review_divs:
                            text = div.get_text(strip=True)
                            if len(text) > 30 and contains_pain_keywords(text, keywords):
                                dislike_reviews.append(text)

                        if not dislike_reviews:
                            continue

                        # Deduplicate review texts
                        unique_reviews = list(dict.fromkeys(dislike_reviews))
                        body = "\n\n---\n\n".join(unique_reviews[:8])

                        signals.append(
                            RawSignalData(
                                source="g2",
                                source_url=reviews_url,
                                title=f"Negative reviews for: {product_name}",
                                body=truncate(body),
                                author="",
                                score=0,
                                comment_count=len(unique_reviews),
                                created_at=datetime.now(timezone.utc),
                                tags=["g2-review", "negative"],
                                metadata_json={
                                    "product_name": product_name,
                                    "category": category_path,
                                    "negative_review_count": len(unique_reviews),
                                },
                            )
                        )

                    except Exception:
                        self.logger.debug(
                            "Failed to scrape G2 reviews: %s", reviews_url
                        )

            except Exception:
                self.logger.exception("Failed to scrape G2 category: %s", category_url)

        self.logger.info("G2 scraper found %d pain signals.", len(signals))
        return signals[:max_posts]
