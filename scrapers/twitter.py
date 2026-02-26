"""Twitter/X scraper stub -- requires expensive API access.

The Twitter API v2 requires a paid Basic plan ($100/month) or higher for
search functionality. This module exists as a placeholder so the registry
is aware of the source, and can be enabled when credentials are available.
"""

import logging

from scrapers import register
from scrapers.base import BaseScraper, RawSignalData

logger = logging.getLogger(__name__)


@register("twitter")
class TwitterScraper(BaseScraper):
    """Stub scraper for Twitter/X. Returns empty results with a warning.

    Twitter API access at the required tier is not currently configured.
    Enable by setting TWITTER_BEARER_TOKEN in your .env and implementing
    the search logic in this module.
    """

    def scrape(self) -> list[RawSignalData]:
        self.logger.warning(
            "Twitter scraper is a stub. Twitter API v2 requires paid access "
            "($100+/month for search). Set TWITTER_BEARER_TOKEN and implement "
            "search logic to enable. Returning empty results."
        )
        return []
