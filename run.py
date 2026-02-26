#!/usr/bin/env python3
"""Main CLI orchestrator for the Opportunity Discovery Engine."""

import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db.connection import init_db, get_session
from db.models import PipelineRun, Opportunity, RawSignal, ExtractedPain
from sqlalchemy import func

import config

console = Console()
logger = logging.getLogger("opportunity_engine")


def setup_logging(verbose: bool = False):
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(config.DATA_DIR / "engine.log"),
        ],
    )


@click.group()
@click.option("--verbose", "-v", is_flag=True, help="Enable debug logging")
def cli(verbose):
    """Opportunity Discovery Engine — Find software product opportunities from online signals."""
    setup_logging(verbose)
    init_db()


@cli.command()
@click.option("--sources", "-s", multiple=True, help="Specific sources to scrape (default: all)")
def scrape(sources):
    """Run scrapers to collect raw signals."""
    from scrapers import get_all_scrapers, get_scraper

    console.print(Panel("Starting signal collection...", style="bold blue"))

    if sources:
        scrapers = [get_scraper(s) for s in sources]
    else:
        scrapers = get_all_scrapers()

    total = 0
    for scraper in scrapers:
        name = scraper.__class__.__name__
        try:
            with console.status(f"[bold green]Scraping {name}..."):
                signals = scraper.run()
                count = len(signals)
                total += count
                console.print(f"  [green]✓[/green] {name}: {count} signals")
        except Exception as e:
            console.print(f"  [red]✗[/red] {name}: {e}")
            logger.exception(f"Scraper {name} failed")

    console.print(f"\n[bold]Total signals collected: {total}[/bold]")


@cli.command()
def extract():
    """Extract pain points from raw signals using AI."""
    from analysis.extractor import PainExtractor
    from utils.cost_tracker import CostTracker

    console.print(Panel("Extracting pain signals...", style="bold blue"))
    tracker = CostTracker()

    with get_session() as session:
        # Get unprocessed signals
        processed_ids = session.query(ExtractedPain.raw_signal_id).distinct()
        signals = (
            session.query(RawSignal)
            .filter(~RawSignal.id.in_(processed_ids))
            .order_by(RawSignal.score.desc())
            .limit(500)
            .all()
        )

        if not signals:
            console.print("[yellow]No new signals to process[/yellow]")
            return

        console.print(f"Processing {len(signals)} signals...")
        extractor = PainExtractor(tracker)
        pains = extractor.extract_batch(signals)
        console.print(f"[green]Extracted {len(pains)} pain points[/green]")
        console.print(f"Cost: ${tracker.get_session_cost():.4f}")


@cli.command()
def cluster():
    """Cluster pain points into opportunities."""
    from analysis.clusterer import OpportunityClusterer
    from utils.cost_tracker import CostTracker

    console.print(Panel("Clustering pain points...", style="bold blue"))
    tracker = CostTracker()

    with get_session() as session:
        # Get unclustered pains
        pains = (
            session.query(ExtractedPain)
            .filter(ExtractedPain.opportunity_id.is_(None))
            .all()
        )

        if not pains:
            console.print("[yellow]No unclustered pain points[/yellow]")
            return

        console.print(f"Clustering {len(pains)} pain points...")
        clusterer = OpportunityClusterer(tracker)
        opportunities = clusterer.cluster(pains)
        console.print(f"[green]Created {len(opportunities)} opportunities[/green]")
        console.print(f"Cost: ${tracker.get_session_cost():.4f}")


@cli.command()
@click.option("--min-signals", default=2, help="Minimum signals to validate")
def validate(min_signals):
    """Validate opportunities with competitive research."""
    from analysis.validator import OpportunityValidator
    from utils.cost_tracker import CostTracker

    console.print(Panel("Validating opportunities...", style="bold blue"))
    tracker = CostTracker()

    with get_session() as session:
        opportunities = (
            session.query(Opportunity)
            .filter(Opportunity.validated_at.is_(None))
            .filter(Opportunity.signal_count >= min_signals)
            .all()
        )

        if not opportunities:
            console.print("[yellow]No opportunities to validate[/yellow]")
            return

        validator = OpportunityValidator(tracker)
        for opp in opportunities:
            try:
                with console.status(f"[bold green]Validating: {opp.title}..."):
                    validator.validate(opp)
                    console.print(f"  [green]✓[/green] {opp.title}")
            except Exception as e:
                console.print(f"  [red]✗[/red] {opp.title}: {e}")
                logger.exception(f"Validation failed for {opp.title}")

        console.print(f"Cost: ${tracker.get_session_cost():.4f}")


@cli.command()
def score():
    """Score all validated opportunities."""
    from analysis.scorer import OpportunityScorer
    from utils.cost_tracker import CostTracker

    console.print(Panel("Scoring opportunities...", style="bold blue"))
    tracker = CostTracker()

    with get_session() as session:
        opportunities = (
            session.query(Opportunity)
            .filter(Opportunity.validated_at.isnot(None))
            .filter(Opportunity.overall_score == 0.0)
            .all()
        )

        if not opportunities:
            console.print("[yellow]No opportunities to score[/yellow]")
            return

        scorer = OpportunityScorer(tracker)
        for opp in opportunities:
            scorer.score(opp)
            console.print(f"  {opp.title}: [bold]{opp.overall_score:.1f}[/bold]/10")

        console.print(f"Cost: ${tracker.get_session_cost():.4f}")


@cli.command()
def specs():
    """Generate build specs for top opportunities."""
    from analysis.spec_generator import SpecGenerator
    from utils.cost_tracker import CostTracker

    console.print(Panel("Generating build specs...", style="bold blue"))
    tracker = CostTracker()

    with get_session() as session:
        opportunities = (
            session.query(Opportunity)
            .filter(Opportunity.overall_score >= 7.0)
            .filter(Opportunity.build_spec.is_(None))
            .order_by(Opportunity.overall_score.desc())
            .limit(5)
            .all()
        )

        if not opportunities:
            console.print("[yellow]No high-scoring opportunities need specs[/yellow]")
            return

        generator = SpecGenerator(tracker)
        for opp in opportunities:
            try:
                with console.status(f"[bold green]Generating spec: {opp.title}..."):
                    generator.generate(opp)
                    console.print(f"  [green]✓[/green] {opp.title}")
            except Exception as e:
                console.print(f"  [red]✗[/red] {opp.title}: {e}")

        console.print(f"Cost: ${tracker.get_session_cost():.4f}")


@cli.command()
def report():
    """Generate weekly markdown report."""
    from reporting.markdown_report import MarkdownReportGenerator
    from reporting.email_sender import EmailSender

    console.print(Panel("Generating report...", style="bold blue"))
    generator = MarkdownReportGenerator()
    path = generator.generate()
    console.print(f"[green]Report saved to: {path}[/green]")

    sender = EmailSender()
    if sender.is_configured():
        if sender.send_report(path):
            console.print("[green]Report emailed successfully[/green]")
    else:
        console.print("[dim]Email not configured — skipping[/dim]")


@cli.command()
def full():
    """Run the complete pipeline: scrape → extract → cluster → validate → score → specs → report."""
    from scrapers import get_all_scrapers
    from analysis.extractor import PainExtractor
    from analysis.clusterer import OpportunityClusterer
    from analysis.validator import OpportunityValidator
    from analysis.scorer import OpportunityScorer
    from analysis.spec_generator import SpecGenerator
    from reporting.markdown_report import MarkdownReportGenerator
    from utils.cost_tracker import CostTracker

    console.print(Panel("[bold]Full Pipeline Run[/bold]", style="bold magenta"))

    # Create pipeline run record
    with get_session() as session:
        run = PipelineRun(config_snapshot={"model": config.AI_MODEL})
        session.add(run)
        session.flush()
        run_id = run.id

    tracker = CostTracker(pipeline_run_id=run_id)

    try:
        # Phase 1: Scrape
        console.print("\n[bold cyan]Phase 1: Scraping signals...[/bold cyan]")
        scrapers = get_all_scrapers()
        total_signals = 0
        for scraper in scrapers:
            name = scraper.__class__.__name__
            try:
                signals = scraper.run()
                total_signals += len(signals)
                console.print(f"  [green]✓[/green] {name}: {len(signals)}")
            except Exception as e:
                console.print(f"  [red]✗[/red] {name}: {e}")

        # Phase 2: Extract
        console.print("\n[bold cyan]Phase 2: Extracting pain points...[/bold cyan]")
        with get_session() as session:
            processed_ids = session.query(ExtractedPain.raw_signal_id).distinct()
            signals = (
                session.query(RawSignal)
                .filter(~RawSignal.id.in_(processed_ids))
                .order_by(RawSignal.score.desc())
                .limit(500)
                .all()
            )
            extractor = PainExtractor(tracker)
            pains = extractor.extract_batch(signals) if signals else []
            console.print(f"  Extracted {len(pains)} pain points")

        # Phase 3: Cluster
        console.print("\n[bold cyan]Phase 3: Clustering into opportunities...[/bold cyan]")
        with get_session() as session:
            unclustered = (
                session.query(ExtractedPain)
                .filter(ExtractedPain.opportunity_id.is_(None))
                .all()
            )
            clusterer = OpportunityClusterer(tracker)
            opportunities = clusterer.cluster(unclustered) if unclustered else []
            console.print(f"  Created {len(opportunities)} opportunities")

        # Phase 4: Validate
        console.print("\n[bold cyan]Phase 4: Validating opportunities...[/bold cyan]")
        with get_session() as session:
            to_validate = (
                session.query(Opportunity)
                .filter(Opportunity.validated_at.is_(None))
                .filter(Opportunity.signal_count >= 2)
                .all()
            )
            validator = OpportunityValidator(tracker)
            for opp in to_validate:
                try:
                    validator.validate(opp)
                    console.print(f"  [green]✓[/green] {opp.title}")
                except Exception as e:
                    console.print(f"  [red]✗[/red] {opp.title}: {e}")

        # Phase 5: Score
        console.print("\n[bold cyan]Phase 5: Scoring...[/bold cyan]")
        with get_session() as session:
            to_score = (
                session.query(Opportunity)
                .filter(Opportunity.validated_at.isnot(None))
                .filter(Opportunity.overall_score == 0.0)
                .all()
            )
            scorer = OpportunityScorer(tracker)
            for opp in to_score:
                scorer.score(opp)
                console.print(f"  {opp.title}: {opp.overall_score:.1f}/10")

        # Phase 6: Generate specs
        console.print("\n[bold cyan]Phase 6: Generating build specs...[/bold cyan]")
        with get_session() as session:
            top_opps = (
                session.query(Opportunity)
                .filter(Opportunity.overall_score >= 7.0)
                .filter(Opportunity.build_spec.is_(None))
                .order_by(Opportunity.overall_score.desc())
                .limit(5)
                .all()
            )
            spec_gen = SpecGenerator(tracker)
            for opp in top_opps:
                try:
                    spec_gen.generate(opp)
                    console.print(f"  [green]✓[/green] {opp.title}")
                except Exception as e:
                    console.print(f"  [red]✗[/red] {opp.title}: {e}")

        # Phase 7: Report
        console.print("\n[bold cyan]Phase 7: Generating report...[/bold cyan]")
        report_gen = MarkdownReportGenerator()
        report_path = report_gen.generate()
        console.print(f"  Report: {report_path}")

        # Update pipeline run
        with get_session() as session:
            run = session.query(PipelineRun).get(run_id)
            run.finished_at = datetime.now(timezone.utc)
            run.status = "completed"
            run.signals_scraped = total_signals
            run.pains_extracted = len(pains)
            run.opportunities_created = len(opportunities)
            run.total_cost_usd = tracker.get_session_cost()

        console.print(Panel(
            f"[bold green]Pipeline complete![/bold green]\n"
            f"Signals: {total_signals} | Pains: {len(pains)} | "
            f"Opportunities: {len(opportunities)} | Cost: ${tracker.get_session_cost():.4f}",
            style="bold green",
        ))

    except Exception as e:
        logger.exception("Pipeline failed")
        with get_session() as session:
            run = session.query(PipelineRun).get(run_id)
            run.finished_at = datetime.now(timezone.utc)
            run.status = "failed"
            run.error_log = str(e)
            run.total_cost_usd = tracker.get_session_cost()
        console.print(f"[bold red]Pipeline failed: {e}[/bold red]")
        raise


@cli.command()
def status():
    """Show current engine status and statistics."""
    with get_session() as session:
        signals = session.query(func.count(RawSignal.id)).scalar()
        pains = session.query(func.count(ExtractedPain.id)).scalar()
        opps = session.query(func.count(Opportunity.id)).scalar()
        top_opp = (
            session.query(Opportunity)
            .order_by(Opportunity.overall_score.desc())
            .first()
        )
        last_run = (
            session.query(PipelineRun)
            .order_by(PipelineRun.started_at.desc())
            .first()
        )
        from db.models import CostLog
        total_cost = session.query(func.sum(CostLog.cost_usd)).scalar() or 0

    table = Table(title="Engine Status")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="bold")

    table.add_row("Raw Signals", str(signals))
    table.add_row("Extracted Pains", str(pains))
    table.add_row("Opportunities", str(opps))
    table.add_row("Total AI Cost", f"${total_cost:.2f}")

    if top_opp:
        table.add_row("Top Opportunity", f"{top_opp.title} ({top_opp.overall_score:.1f}/10)")
    if last_run:
        table.add_row("Last Run", f"{last_run.started_at} ({last_run.status})")

    console.print(table)


@cli.command()
@click.option("--host", default=None, help="Dashboard host")
@click.option("--port", default=None, type=int, help="Dashboard port")
def dashboard(host, port):
    """Start the web dashboard."""
    import uvicorn
    from reporting.dashboard.app import app

    host = host or config.DASHBOARD_HOST
    port = port or config.DASHBOARD_PORT
    console.print(f"[bold]Starting dashboard at http://{host}:{port}[/bold]")
    uvicorn.run(app, host=host, port=port)


@cli.command()
@click.option("--schedule", default="0 6 * * 1", help="Cron schedule (default: Monday 6 AM)")
def cron_install(schedule):
    """Install weekly cron job."""
    from scheduler import install_cron
    if install_cron(schedule):
        console.print(f"[green]Cron job installed: {schedule}[/green]")
    else:
        console.print("[red]Failed to install cron job[/red]")


@cli.command()
def cron_remove():
    """Remove cron job."""
    from scheduler import uninstall_cron
    uninstall_cron()
    console.print("[green]Cron job removed[/green]")


@cli.command()
def feedback():
    """Interactive feedback CLI."""
    from feedback.cli import feedback_cli
    feedback_cli(standalone_mode=False)


if __name__ == "__main__":
    cli()
