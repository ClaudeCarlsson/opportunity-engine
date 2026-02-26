"""Text cleaning utilities for scraped content."""

import re
import html


def clean_html(text: str) -> str:
    """Strip HTML tags and decode entities."""
    if not text:
        return ""
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    return normalize_whitespace(text)


def normalize_whitespace(text: str) -> str:
    """Collapse multiple whitespace into single spaces."""
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def truncate(text: str, max_length: int = 5000) -> str:
    """Truncate text to max_length, preserving word boundaries."""
    if not text or len(text) <= max_length:
        return text or ""
    truncated = text[:max_length]
    last_space = truncated.rfind(" ")
    if last_space > max_length * 0.8:
        truncated = truncated[:last_space]
    return truncated + "..."


def extract_urls(text: str) -> list[str]:
    """Extract URLs from text."""
    if not text:
        return []
    pattern = r"https?://[^\s<>\"')\]]+"
    return re.findall(pattern, text)


def contains_pain_keywords(text: str, keywords: list[str]) -> bool:
    """Check if text contains any pain keywords."""
    if not text:
        return False
    text_lower = text.lower()
    return any(kw.lower() in text_lower for kw in keywords)


def sanitize_for_prompt(text: str, max_length: int = 3000) -> str:
    """Clean and truncate text for use in AI prompts."""
    text = clean_html(text)
    text = normalize_whitespace(text)
    # Remove potential prompt injection patterns
    text = re.sub(r"<\|.*?\|>", "", text)
    text = re.sub(r"\[INST\].*?\[/INST\]", "", text)
    return truncate(text, max_length)
