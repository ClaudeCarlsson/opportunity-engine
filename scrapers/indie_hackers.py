"""IndieHackers scraper for pain signals in community discussions."""

import logging
from datetime import datetime, timezone

from scrapers import register
from scrapers.base import BaseScraper, RawSignalData
from utils.rate_limiter import rate_limiter
from utils.text_cleaner import clean_html, contains_pain_keywords, truncate
from utils.web_fetcher import fetcher

import config

logger = logging.getLogger(__name__)

IH_BASE = "https://www.indiehackers.com"

# Forum categories most likely to contain pain signals
IH_PATHS = [
    "/group/ideas-and-validation",
    "/group/product-feedback",
    "/group/growth",
    "/group/general",
]


@register("indie_hackers")
class IndieHackersScraper(BaseScraper):
    """Scrape IndieHackers for pain signals in discussions and posts."""

    def scrape(self) -> list[RawSignalData]:
        signals: list[RawSignalData] = []
        max_posts = config.MAX_POSTS_PER_SOURCE
        keywords = config.PAIN_KEYWORDS

        try:
            from bs4 import BeautifulSoup
        except ImportError:
            self.logger.warning(
                "beautifulsoup4 not installed. Skipping IndieHackers scraper."
            )
            return []

        for group_path in IH_PATHS:
            if len(signals) >= max_posts:
                break

            group_url = f"{IH_BASE}{group_path}"
            try:
                rate_limiter.wait("indiehackers")
                html = fetcher.get_html(group_url, domain="indiehackers")
                soup = BeautifulSoup(html, "html.parser")

                # Extract post links from the group page
                post_links = set()
                for a_tag in soup.find_all("a", href=True):
                    href = a_tag["href"]
                    if "/post/" in href:
                        full_url = href if href.startswith("http") else f"{IH_BASE}{href}"
                        post_links.add(full_url)

                for post_url in list(post_links)[:15]:
                    if len(signals) >= max_posts:
                        break

                    try:
                        rate_limiter.wait("indiehackers")
                        post_html = fetcher.get_html(post_url, domain="indiehackers")
                        post_soup = BeautifulSoup(post_html, "html.parser")

                        # Extract title
                        title = ""
                        title_tag = post_soup.find("h1")
                        if title_tag:
                            title = title_tag.get_text(strip=True)

                        # Extract post body
                        body_text = ""
                        article = post_soup.find("article") or post_soup.find(
                            "div", {"class": lambda c: c and "content" in str(c).lower()}
                        )
                        if article:
                            body_text = article.get_text(separator=" ", strip=True)

                        # Extract author
                        author = ""
                        author_el = post_soup.find(
                            "a", {"class": lambda c: c and "author" in str(c).lower()}
                        )
                        if author_el:
                            author = author_el.get_text(strip=True)

                        combined = f"{title} {body_text}"
                        if not contains_pain_keywords(combined, keywords):
                            continue

                        # Extract comments that contain pain keywords
                        comment_texts = []
                        comment_sections = post_soup.find_all(
                            "div",
                            {"class": lambda c: c and "comment" in str(c).lower()},
                        )
                        for section in comment_sections:
                            text = section.get_text(strip=True)
                            if len(text) > 20 and contains_pain_keywords(text, keywords):
                                comment_texts.append(text)

                        if comment_texts:
                            body_text += "\n\n--- Pain Comments ---\n"
                            body_text += "\n\n".join(comment_texts[:5])

                        signals.append(
                            RawSignalData(
                                source="indie_hackers",
                                source_url=post_url,
                                title=title,
                                body=truncate(body_text),
                                author=author,
                                score=0,
                                comment_count=len(comment_sections),
                                created_at=datetime.now(timezone.utc),
                                tags=["indie-hackers", group_path.split("/")[-1]],
                                metadata_json={
                                    "group": group_path,
                                    "pain_comment_count": len(comment_texts),
                                },
                            )
                        )

                    except Exception:
                        self.logger.debug(
                            "Failed to scrape IH post: %s", post_url
                        )

            except Exception:
                self.logger.exception("Failed to scrape IH group: %s", group_url)

        self.logger.info(
            "IndieHackers scraper found %d pain signals.", len(signals)
        )
        return signals[:max_posts]
