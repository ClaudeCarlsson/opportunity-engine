"""Product Hunt scraper for recently launched products with negative feedback."""

import logging
from datetime import datetime, timezone

from scrapers import register
from scrapers.base import BaseScraper, RawSignalData
from utils.rate_limiter import rate_limiter
from utils.text_cleaner import clean_html, contains_pain_keywords, truncate
from utils.web_fetcher import fetcher

import config

logger = logging.getLogger(__name__)

PH_BASE_URL = "https://www.producthunt.com"


@register("producthunt")
class ProductHuntScraper(BaseScraper):
    """Scrape Product Hunt for new launches and negative feedback signals."""

    def scrape(self) -> list[RawSignalData]:
        signals: list[RawSignalData] = []
        max_posts = config.MAX_POSTS_PER_SOURCE
        keywords = config.PAIN_KEYWORDS

        # Scrape the main page and topic pages for new products
        pages_to_scrape = [
            f"{PH_BASE_URL}/topics/developer-tools",
            f"{PH_BASE_URL}/topics/saas",
            f"{PH_BASE_URL}/topics/productivity",
            f"{PH_BASE_URL}/topics/no-code",
        ]

        try:
            from bs4 import BeautifulSoup
        except ImportError:
            self.logger.warning("beautifulsoup4 not installed. Skipping Product Hunt scraper.")
            return []

        for page_url in pages_to_scrape:
            if len(signals) >= max_posts:
                break

            try:
                rate_limiter.wait("producthunt")
                html = fetcher.get_html(page_url, domain="producthunt")
                soup = BeautifulSoup(html, "html.parser")

                # Product Hunt uses dynamic rendering, so extract what we can
                # from the server-rendered HTML. Look for product cards.
                product_links = set()
                for a_tag in soup.find_all("a", href=True):
                    href = a_tag["href"]
                    if href.startswith("/posts/") and href not in product_links:
                        product_links.add(href)

                for link in list(product_links)[:20]:
                    if len(signals) >= max_posts:
                        break

                    product_url = f"{PH_BASE_URL}{link}"
                    try:
                        rate_limiter.wait("producthunt")
                        product_html = fetcher.get_html(product_url, domain="producthunt")
                        product_soup = BeautifulSoup(product_html, "html.parser")

                        title = ""
                        title_tag = product_soup.find("h1")
                        if title_tag:
                            title = title_tag.get_text(strip=True)

                        # Extract description
                        description = ""
                        meta_desc = product_soup.find("meta", attrs={"name": "description"})
                        if meta_desc:
                            description = meta_desc.get("content", "")

                        # Extract comments/reviews
                        comments_text = []
                        comment_sections = product_soup.find_all(
                            "div", {"class": lambda c: c and "comment" in c.lower()}
                        ) or product_soup.find_all("p")

                        for section in comment_sections[:30]:
                            text = section.get_text(strip=True)
                            if len(text) > 20 and contains_pain_keywords(text, keywords):
                                comments_text.append(text)

                        if not comments_text and not contains_pain_keywords(
                            f"{title} {description}", keywords
                        ):
                            continue

                        body_text = description
                        if comments_text:
                            body_text += "\n\n--- User Comments ---\n"
                            body_text += "\n".join(comments_text[:10])

                        signals.append(
                            RawSignalData(
                                source="producthunt",
                                source_url=product_url,
                                title=title,
                                body=truncate(body_text),
                                author="",
                                score=0,
                                comment_count=len(comments_text),
                                created_at=datetime.now(timezone.utc),
                                tags=["product-launch"],
                                metadata_json={
                                    "topic_page": page_url,
                                    "pain_comments_count": len(comments_text),
                                },
                            )
                        )

                    except Exception:
                        self.logger.debug("Failed to scrape product page: %s", product_url)

            except Exception:
                self.logger.exception("Failed to scrape PH page: %s", page_url)

        self.logger.info("ProductHunt scraper found %d pain signals.", len(signals))
        return signals[:max_posts]
