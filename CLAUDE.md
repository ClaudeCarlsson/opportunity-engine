# CLAUDE.md

## Project Overview
Opportunity Discovery Engine — automated pipeline that scrapes pain signals from online communities, uses Claude AI to analyze/cluster/score them into product opportunities, and produces weekly reports with build specs.

## Tech Stack
- Python 3.12, SQLAlchemy ORM (SQLite dev / PostgreSQL prod)
- Anthropic Claude API (Sonnet for analysis)
- FastAPI + HTMX + Tailwind for dashboard
- PRAW (Reddit), httpx, BeautifulSoup for scraping
- Click + Rich for CLI
- Docker + docker-compose for deployment

## Quick Start
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # fill in API keys
python run.py full     # run complete pipeline
python run.py dashboard  # start web UI on :8080
```

## Project Structure
```
run.py              — CLI entry point (13 commands)
config.py           — Centralized config, env vars, constants
db/                 — SQLAlchemy models + connection + Alembic migrations
scrapers/           — 12 scrapers with @register auto-discovery
analysis/           — AI pipeline: extract → cluster → validate → score → spec
feedback/           — Learning loop: tracker, weight learner, CLI
reporting/          — Markdown reports, email sender, FastAPI dashboard
utils/              — Rate limiter, web fetcher, text cleaner, cost tracker
```

## Key Commands
```bash
python run.py scrape          # collect raw signals
python run.py extract         # AI pain extraction
python run.py cluster         # group into opportunities
python run.py validate        # competitive research
python run.py score           # multi-dimensional scoring
python run.py specs           # generate build specs
python run.py report          # weekly markdown report
python run.py full            # run entire pipeline
python run.py dashboard       # start web dashboard
python run.py status          # show engine stats
python run.py feedback        # interactive feedback CLI
```

## Database
- 7 tables: raw_signals, extracted_pains, opportunities, feedback, scoring_weights, pipeline_runs, cost_log
- `from db.connection import init_db, get_session` — use `get_session()` as context manager
- SQLite at `data/opportunity_engine.db` by default

## Conventions
- All scrapers extend `BaseScraper` and use `@register("name")` decorator
- All AI calls go through `analysis/prompts.py` for prompt templates
- Cost tracking via `utils/cost_tracker.py` — every Claude call is logged
- Rate limiting via `utils/rate_limiter.py` — call `rate_limiter.wait(domain)`
- Use `logging.getLogger(__name__)` in every module

## Environment Variables
See `.env.example` for all variables. Key ones:
- `ANTHROPIC_API_KEY` — required for AI pipeline
- `DATABASE_URL` — defaults to SQLite
- `REDDIT_CLIENT_ID/SECRET` — for Reddit scraper
- `GITHUB_TOKEN` — for GitHub issues scraper

## Docker
```bash
docker-compose up              # dashboard + postgres
docker-compose --profile pipeline run pipeline  # run pipeline
docker-compose --profile scheduled up           # with weekly cron
```
