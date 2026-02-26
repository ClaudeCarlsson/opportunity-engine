"""Reddit scraper using PRAW to find pain signals in subreddit posts and comments."""

import logging
from datetime import datetime, timezone

import config
from scrapers import register
from scrapers.base import BaseScraper, RawSignalData
from utils.text_cleaner import contains_pain_keywords, truncate

logger = logging.getLogger(__name__)


@register("reddit")
class RedditScraper(BaseScraper):
    """Scrape Reddit for posts and comments containing pain keywords."""

    def scrape(self) -> list[RawSignalData]:
        if not config.REDDIT_CLIENT_ID or not config.REDDIT_CLIENT_SECRET:
            self.logger.warning(
                "Reddit credentials not configured (REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET). "
                "Skipping Reddit scraper."
            )
            return []

        try:
            import praw
        except ImportError:
            self.logger.warning("praw not installed. Skipping Reddit scraper.")
            return []

        try:
            reddit = praw.Reddit(
                client_id=config.REDDIT_CLIENT_ID,
                client_secret=config.REDDIT_CLIENT_SECRET,
                user_agent=config.REDDIT_USER_AGENT,
            )
        except Exception:
            self.logger.exception("Failed to initialize PRAW client.")
            return []

        signals: list[RawSignalData] = []
        keywords = config.PAIN_KEYWORDS
        max_posts = config.MAX_POSTS_PER_SOURCE
        limit_per_sub = max(10, max_posts // max(len(config.SUBREDDITS), 1))

        for sub_name in config.SUBREDDITS:
            if len(signals) >= max_posts:
                break

            try:
                subreddit = reddit.subreddit(sub_name)
                posts = list(subreddit.hot(limit=limit_per_sub)) + list(
                    subreddit.new(limit=limit_per_sub)
                )

                # Deduplicate by post id
                seen_ids: set[str] = set()
                unique_posts = []
                for post in posts:
                    if post.id not in seen_ids:
                        seen_ids.add(post.id)
                        unique_posts.append(post)

                for post in unique_posts:
                    if len(signals) >= max_posts:
                        break

                    combined_text = f"{post.title} {post.selftext}"
                    if not contains_pain_keywords(combined_text, keywords):
                        continue

                    signals.append(
                        RawSignalData(
                            source="reddit",
                            source_url=f"https://reddit.com{post.permalink}",
                            title=post.title,
                            body=truncate(post.selftext),
                            author=str(getattr(post, "author", "") or ""),
                            score=int(post.score),
                            comment_count=int(post.num_comments),
                            created_at=datetime.fromtimestamp(
                                post.created_utc, tz=timezone.utc
                            ),
                            subreddit=sub_name,
                            tags=[],
                            metadata_json={
                                "upvote_ratio": post.upvote_ratio,
                                "flair": post.link_flair_text,
                                "is_self": post.is_self,
                            },
                        )
                    )

                    # Also scan top-level comments for pain signals
                    try:
                        post.comments.replace_more(limit=0)
                        for comment in post.comments[:20]:
                            if len(signals) >= max_posts:
                                break
                            comment_body = getattr(comment, "body", "") or ""
                            if contains_pain_keywords(comment_body, keywords):
                                signals.append(
                                    RawSignalData(
                                        source="reddit",
                                        source_url=f"https://reddit.com{comment.permalink}",
                                        title=f"Comment on: {post.title}",
                                        body=truncate(comment_body),
                                        author=str(
                                            getattr(comment, "author", "") or ""
                                        ),
                                        score=int(comment.score),
                                        comment_count=0,
                                        created_at=datetime.fromtimestamp(
                                            comment.created_utc, tz=timezone.utc
                                        ),
                                        subreddit=sub_name,
                                        tags=["comment"],
                                        metadata_json={
                                            "parent_post_id": post.id,
                                            "parent_title": post.title,
                                        },
                                    )
                                )
                    except Exception:
                        self.logger.debug(
                            "Failed to fetch comments for post %s", post.id
                        )

            except Exception:
                self.logger.exception("Failed to scrape subreddit r/%s", sub_name)

        self.logger.info(
            "Reddit scraper found %d pain signals across %d subreddits.",
            len(signals),
            len(config.SUBREDDITS),
        )
        return signals
