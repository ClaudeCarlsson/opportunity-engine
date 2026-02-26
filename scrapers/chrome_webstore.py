"""Chrome Web Store scraper for low-rated extension reviews."""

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

CWS_BASE = "https://chromewebstore.google.com"

# Popular extension categories likely to have pain signals
EXTENSION_CATEGORIES = [
    "/category/extensions/productivity",
    "/category/extensions/developer-tools",
    "/category/extensions/communication",
]


@register("chrome_webstore")
class ChromeWebStoreScraper(BaseScraper):
    """Scrape Chrome Web Store for negative reviews on popular extensions."""

    def scrape(self) -> list[RawSignalData]:
        signals: list[RawSignalData] = []
        max_posts = config.MAX_POSTS_PER_SOURCE
        keywords = config.PAIN_KEYWORDS

        try:
            from bs4 import BeautifulSoup
        except ImportError:
            self.logger.warning(
                "beautifulsoup4 not installed. Skipping Chrome Web Store scraper."
            )
            return []

        for category_path in EXTENSION_CATEGORIES:
            if len(signals) >= max_posts:
                break

            category_url = f"{CWS_BASE}{category_path}"
            try:
                rate_limiter.wait("chrome_webstore")
                html = fetcher.get_html(category_url, domain="chrome_webstore")
                soup = BeautifulSoup(html, "html.parser")

                # Extract extension links from the category page
                extension_links = set()
                for a_tag in soup.find_all("a", href=True):
                    href = a_tag["href"]
                    if "/detail/" in href:
                        full_url = href if href.startswith("http") else f"{CWS_BASE}{href}"
                        extension_links.add(full_url)

                for ext_url in list(extension_links)[:15]:
                    if len(signals) >= max_posts:
                        break

                    try:
                        rate_limiter.wait("chrome_webstore")
                        ext_html = fetcher.get_html(ext_url, domain="chrome_webstore")
                        ext_soup = BeautifulSoup(ext_html, "html.parser")

                        # Extract extension name
                        ext_name = ""
                        h1 = ext_soup.find("h1")
                        if h1:
                            ext_name = h1.get_text(strip=True)

                        # Extract rating if visible
                        rating_text = ""
                        for span in ext_soup.find_all("span"):
                            text = span.get_text(strip=True)
                            if re.match(r"^\d\.\d$", text):
                                rating_text = text
                                break

                        # Extract user count
                        user_count = ""
                        for el in ext_soup.find_all(string=re.compile(r"\d+[\d,]* users")):
                            user_count = el.strip()
                            break

                        # Look for review text with pain keywords
                        review_texts = []
                        # Reviews may be in various containers
                        review_containers = ext_soup.find_all(
                            ["div", "p", "span"],
                            string=lambda t: t and len(t) > 30,
                        )
                        for container in review_containers:
                            text = container.get_text(strip=True)
                            if contains_pain_keywords(text, keywords):
                                review_texts.append(text)

                        if not review_texts:
                            continue

                        body = "\n\n".join(review_texts[:10])

                        signals.append(
                            RawSignalData(
                                source="chrome_webstore",
                                source_url=ext_url,
                                title=f"Reviews for: {ext_name}",
                                body=truncate(body),
                                author="",
                                score=0,
                                comment_count=len(review_texts),
                                created_at=datetime.now(timezone.utc),
                                tags=["extension-review", "negative"],
                                metadata_json={
                                    "extension_name": ext_name,
                                    "rating": rating_text,
                                    "user_count": user_count,
                                    "category": category_path,
                                    "pain_review_count": len(review_texts),
                                },
                            )
                        )

                    except Exception:
                        self.logger.debug("Failed to scrape extension: %s", ext_url)

            except Exception:
                self.logger.exception("Failed to scrape CWS category: %s", category_url)

        self.logger.info(
            "Chrome Web Store scraper found %d pain signals.", len(signals)
        )
        return signals[:max_posts]
