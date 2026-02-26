"""FastAPI dashboard application with HTMX + Tailwind."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from datetime import datetime, timezone
from fastapi import FastAPI, Request, Form, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, desc

from db.connection import init_db, get_session
from db.models import (
    Opportunity, RawSignal, ExtractedPain, Feedback,
    PipelineRun, CostLog, ScoringWeight,
)
import config

app = FastAPI(title="Opportunity Discovery Engine")

DASHBOARD_DIR = Path(__file__).parent
app.mount("/static", StaticFiles(directory=DASHBOARD_DIR / "static"), name="static")
templates = Jinja2Templates(directory=DASHBOARD_DIR / "templates")


@app.on_event("startup")
def startup():
    init_db()


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    with get_session() as session:
        total_signals = session.query(func.count(RawSignal.id)).scalar()
        total_pains = session.query(func.count(ExtractedPain.id)).scalar()
        total_opps = session.query(func.count(Opportunity.id)).scalar()
        total_cost = session.query(func.sum(CostLog.cost_usd)).scalar() or 0
        top_opps = (
            session.query(Opportunity)
            .filter(Opportunity.overall_score > 0)
            .order_by(desc(Opportunity.overall_score))
            .limit(10)
            .all()
        )
        last_run = (
            session.query(PipelineRun)
            .order_by(desc(PipelineRun.started_at))
            .first()
        )

        return templates.TemplateResponse("home.html", {
            "request": request,
            "total_signals": total_signals,
            "total_pains": total_pains,
            "total_opps": total_opps,
            "total_cost": total_cost,
            "top_opps": top_opps,
            "last_run": last_run,
        })


@app.get("/opportunities", response_class=HTMLResponse)
def opportunities(
    request: Request,
    sort: str = Query("score", pattern="^(score|date|signals|category)$"),
    category: str = Query(None),
    min_score: float = Query(0.0),
    page: int = Query(1, ge=1),
):
    per_page = 20
    with get_session() as session:
        q = session.query(Opportunity).filter(Opportunity.overall_score >= min_score)

        if category:
            q = q.filter(Opportunity.category == category)

        if sort == "score":
            q = q.order_by(desc(Opportunity.overall_score))
        elif sort == "date":
            q = q.order_by(desc(Opportunity.created_at))
        elif sort == "signals":
            q = q.order_by(desc(Opportunity.signal_count))
        else:
            q = q.order_by(Opportunity.category, desc(Opportunity.overall_score))

        total = q.count()
        opps = q.offset((page - 1) * per_page).limit(per_page).all()
        categories = (
            session.query(Opportunity.category)
            .filter(Opportunity.category.isnot(None))
            .distinct()
            .all()
        )

        return templates.TemplateResponse("opportunities.html", {
            "request": request,
            "opportunities": opps,
            "categories": [c[0] for c in categories],
            "current_sort": sort,
            "current_category": category,
            "min_score": min_score,
            "page": page,
            "total": total,
            "total_pages": (total + per_page - 1) // per_page,
        })


@app.get("/opportunity/{opp_id}", response_class=HTMLResponse)
def opportunity_detail(request: Request, opp_id: int):
    with get_session() as session:
        opp = session.query(Opportunity).get(opp_id)
        if not opp:
            return HTMLResponse("Not found", status_code=404)

        pains = (
            session.query(ExtractedPain)
            .filter(ExtractedPain.opportunity_id == opp_id)
            .all()
        )
        feedback_entries = (
            session.query(Feedback)
            .filter(Feedback.opportunity_id == opp_id)
            .order_by(desc(Feedback.created_at))
            .all()
        )

        return templates.TemplateResponse("opportunity_detail.html", {
            "request": request,
            "opp": opp,
            "pains": pains,
            "feedback_entries": feedback_entries,
        })


@app.post("/opportunity/{opp_id}/feedback")
def submit_feedback(opp_id: int, rating: int = Form(...), decision: str = Form(...), notes: str = Form("")):
    from feedback.tracker import FeedbackTracker
    tracker = FeedbackTracker()
    tracker.record(opp_id, rating, decision, notes)
    return RedirectResponse(f"/opportunity/{opp_id}", status_code=303)


@app.get("/feedback", response_class=HTMLResponse)
def feedback_page(request: Request):
    with get_session() as session:
        entries = (
            session.query(Feedback, Opportunity.title)
            .join(Opportunity)
            .order_by(desc(Feedback.created_at))
            .all()
        )
        return templates.TemplateResponse("feedback.html", {
            "request": request,
            "entries": entries,
        })


@app.get("/sources", response_class=HTMLResponse)
def sources(request: Request):
    with get_session() as session:
        source_stats = (
            session.query(
                RawSignal.source,
                func.count(RawSignal.id),
                func.max(RawSignal.scraped_at),
            )
            .group_by(RawSignal.source)
            .all()
        )
        return templates.TemplateResponse("sources.html", {
            "request": request,
            "source_stats": source_stats,
        })


@app.get("/runs", response_class=HTMLResponse)
def runs(request: Request):
    with get_session() as session:
        pipeline_runs = (
            session.query(PipelineRun)
            .order_by(desc(PipelineRun.started_at))
            .limit(50)
            .all()
        )
        return templates.TemplateResponse("runs.html", {
            "request": request,
            "runs": pipeline_runs,
        })


@app.get("/settings", response_class=HTMLResponse)
def settings(request: Request):
    with get_session() as session:
        weights = session.query(ScoringWeight).all()
        return templates.TemplateResponse("settings.html", {
            "request": request,
            "weights": weights,
            "config": {
                "ai_model": config.AI_MODEL,
                "cost_limit": config.AI_COST_LIMIT_USD,
                "scrape_delay": config.SCRAPE_DELAY_SECONDS,
                "max_posts": config.MAX_POSTS_PER_SOURCE,
            },
        })


@app.post("/settings/weights")
def update_weights(request: Request):
    """Update scoring weights via HTMX form."""
    import asyncio

    async def _process():
        form = await request.form()
        with get_session() as session:
            for weight in session.query(ScoringWeight).all():
                new_val = form.get(f"weight_{weight.dimension}")
                if new_val:
                    weight.weight = float(new_val)
                    weight.updated_at = datetime.now(timezone.utc)
        return RedirectResponse("/settings", status_code=303)

    return asyncio.run(_process())


# HTMX partial endpoints
@app.get("/htmx/opportunity-row/{opp_id}", response_class=HTMLResponse)
def htmx_opportunity_row(request: Request, opp_id: int):
    with get_session() as session:
        opp = session.query(Opportunity).get(opp_id)
        if not opp:
            return HTMLResponse("")
        return templates.TemplateResponse("partials/opportunity_row.html", {
            "request": request,
            "opp": opp,
        })
