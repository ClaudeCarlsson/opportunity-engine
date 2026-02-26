# Opportunity Discovery Engine

Automated software opportunity discovery from online community signals. Scrapes pain points from Reddit, Hacker News, Stack Overflow, GitHub, and 8+ other sources — then uses Claude AI to extract, cluster, validate, score, and generate build specs for the best product opportunities.

## How It Works

```
Scrape → Extract → Cluster → Validate → Score → Spec → Report
```

1. **Scrape** — 12 scrapers collect raw signals from online communities
2. **Extract** — Claude AI identifies pain points, affected users, and workarounds
3. **Cluster** — Similar pains are grouped into product opportunities
4. **Validate** — Competitive research, trend analysis, and market estimation
5. **Score** — Multi-dimensional scoring (pain, market, feasibility, timing, monetization)
6. **Spec** — Build specs generated for top-scoring opportunities
7. **Report** — Weekly markdown reports with rankings and recommendations

## Quick Start

```bash
# Clone and setup
git clone https://github.com/ClaudeCarlsson/opportunity-engine.git
cd opportunity-engine
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Configure
cp .env.example .env
# Edit .env with your API keys (ANTHROPIC_API_KEY required)

# Initialize database
python run.py status

# Run the full pipeline
python run.py full

# Or run individual stages
python run.py scrape
python run.py extract
python run.py cluster
python run.py validate
python run.py score
python run.py specs
python run.py report

# Start web dashboard
python run.py dashboard
```

## Web Dashboard

FastAPI + HTMX + Tailwind dashboard at `http://localhost:8080`:

- **Home** — Overview stats, top opportunities
- **Opportunities** — Sortable/filterable list with scores
- **Opportunity Detail** — Score breakdown, AI verdict, build spec, pain signals
- **Sources** — Signal counts per scraper
- **Feedback** — Rate opportunities to improve scoring
- **Runs** — Pipeline execution history
- **Settings** — Scoring weights, configuration

## Data Sources

| Source | Method | Signals |
|--------|--------|---------|
| Reddit | PRAW API | Pain posts + comments from 20 subreddits |
| Hacker News | Algolia API | Ask HN / Show HN discussions |
| Stack Overflow | SE API | Tagged questions with pain keywords |
| GitHub | Search API | Bug reports, feature requests |
| Product Hunt | Web scraping | Negative feedback on launches |
| Chrome Web Store | Web scraping | Low-rated extension reviews |
| G2 | Web scraping | Negative software reviews |
| IndieHackers | Web scraping | Community discussions |
| Google Trends | pytrends | Trend validation data |
| Job Postings | HN + RemoteOK | Tool/skill demand signals |
| Flippa | Web scraping | SaaS revenue signals |
| Twitter/X | Stub | (Requires paid API access) |

## Scoring Dimensions

Each opportunity is scored 0-10 on five dimensions:

- **Pain** — Signal count, intensity, frequency
- **Market** — Search volume, trend direction, competition level
- **Feasibility** — Technical complexity, team size needed
- **Timing** — Trend momentum, competitor maturity
- **Monetization** — Willingness to pay, revenue signals

Weights are adjustable and learn from your feedback over time.

## Feedback Learning Loop

Rate opportunities and the scoring algorithm improves:

```bash
python run.py feedback     # CLI feedback interface
```

Or use the web dashboard to rate opportunities. The system adjusts scoring weights based on correlation between dimension scores and your ratings.

## Docker Deployment

```bash
# Dashboard + PostgreSQL
docker-compose up

# Run pipeline once
docker-compose --profile pipeline run pipeline

# With weekly scheduler (Monday 6 AM)
docker-compose --profile scheduled up
```

## Configuration

All configuration via environment variables (see `.env.example`):

| Variable | Description | Default |
|----------|-------------|---------|
| `ANTHROPIC_API_KEY` | Claude API key | (required) |
| `DATABASE_URL` | Database connection string | SQLite |
| `AI_MODEL` | Claude model to use | claude-sonnet-4-20250514 |
| `AI_COST_LIMIT_USD` | Budget cap for AI calls | 50.00 |
| `MAX_POSTS_PER_SOURCE` | Signals per scraper run | 100 |
| `REDDIT_CLIENT_ID` | Reddit API credentials | (optional) |
| `GITHUB_TOKEN` | GitHub API token | (optional) |

## Project Structure

```
run.py                  — CLI entry point (13 commands)
config.py               — Configuration and constants
db/
  models.py             — 7 SQLAlchemy models
  connection.py         — Database session management
  migrations/           — Alembic schema migrations
scrapers/
  base.py               — BaseScraper ABC + RawSignalData
  reddit.py             — Reddit scraper (PRAW)
  hackernews.py         — Hacker News (Algolia API)
  stackoverflow.py      — Stack Overflow (SE API)
  github_issues.py      — GitHub Issues (Search API)
  ... (8 more)
analysis/
  prompts.py            — All Claude prompt templates
  extractor.py          — Pain signal extraction
  clusterer.py          — Opportunity clustering
  validator.py          — Competitive validation
  scorer.py             — Multi-dimensional scoring
  spec_generator.py     — Build spec generation
feedback/
  tracker.py            — Feedback recording
  learner.py            — Weight adjustment algorithm
  cli.py                — Feedback CLI
reporting/
  markdown_report.py    — Weekly report generator
  email_sender.py       — Email delivery
  dashboard/            — FastAPI web dashboard
utils/
  rate_limiter.py       — Per-domain rate limiting
  web_fetcher.py        — HTTP client with caching
  text_cleaner.py       — Text processing utilities
  cost_tracker.py       — AI API cost tracking
```

## License

MIT
