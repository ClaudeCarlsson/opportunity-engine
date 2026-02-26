"""Centralized configuration with environment variable loading."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Paths
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
REPORTS_DIR = DATA_DIR / "reports"
CACHE_DIR = DATA_DIR / "cache"

# Ensure directories exist
for d in (DATA_DIR, REPORTS_DIR, CACHE_DIR):
    d.mkdir(parents=True, exist_ok=True)

# Database
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR}/opportunity_engine.db")

# Anthropic
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
AI_MODEL = os.getenv("AI_MODEL", "claude-sonnet-4-20250514")
AI_MAX_TOKENS = int(os.getenv("AI_MAX_TOKENS", "4096"))
AI_COST_LIMIT_USD = float(os.getenv("AI_COST_LIMIT_USD", "50.0"))

# Reddit
REDDIT_CLIENT_ID = os.getenv("REDDIT_CLIENT_ID", "")
REDDIT_CLIENT_SECRET = os.getenv("REDDIT_CLIENT_SECRET", "")
REDDIT_USER_AGENT = os.getenv("REDDIT_USER_AGENT", "opportunity-engine/1.0")

# GitHub
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")

# Email
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
EMAIL_TO = os.getenv("EMAIL_TO", "")

# Dashboard
DASHBOARD_HOST = os.getenv("DASHBOARD_HOST", "0.0.0.0")
DASHBOARD_PORT = int(os.getenv("DASHBOARD_PORT", "8080"))
DASHBOARD_SECRET_KEY = os.getenv("DASHBOARD_SECRET_KEY", "change-me-in-production")

# Scraping
SCRAPE_DELAY_SECONDS = float(os.getenv("SCRAPE_DELAY_SECONDS", "2"))
MAX_POSTS_PER_SOURCE = int(os.getenv("MAX_POSTS_PER_SOURCE", "100"))

# Pain keywords for signal detection
PAIN_KEYWORDS = [
    "frustrated", "annoying", "hate", "wish there was", "looking for",
    "alternative to", "broken", "doesn't work", "impossible", "painful",
    "struggle", "can't find", "need a tool", "anyone know", "help me",
    "is there a", "switched from", "migrating from", "gave up on",
    "waste of time", "too expensive", "overpriced", "buggy", "slow",
    "unreliable", "terrible", "worst", "sucks", "fed up", "deal breaker",
]

# Subreddits to monitor
SUBREDDITS = [
    "SaaS", "startups", "Entrepreneur", "smallbusiness", "webdev",
    "programming", "devops", "sysadmin", "datascience", "machinelearning",
    "selfhosted", "nocode", "opensource", "ProductManagement", "marketing",
    "ecommerce", "freelance", "digitalnomad", "indiehackers", "microsaas",
]

# HN & SO tags
HN_SEARCH_TAGS = ["ask_hn", "show_hn"]
SO_TAGS = ["automation", "api", "saas", "workflow", "integration", "devtools"]
