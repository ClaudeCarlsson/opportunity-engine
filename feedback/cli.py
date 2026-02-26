"""CLI interface for the feedback and learning loop."""

import logging
import sys

import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from db.connection import get_session, init_db
from db.models import Opportunity
from feedback.learner import WeightLearner
from feedback.tracker import FeedbackTracker

logger = logging.getLogger(__name__)
console = Console()


@click.group("feedback")
def feedback_cli():
    """Feedback and learning loop for opportunity scoring."""
    init_db()


@feedback_cli.command()
def rate():
    """Interactively rate top opportunities."""
    tracker = FeedbackTracker()

    with get_session() as session:
        opportunities = (
            session.query(Opportunity)
            .filter(Opportunity.overall_score > 0)
            .order_by(Opportunity.overall_score.desc())
            .limit(10)
            .all()
        )
        session.expunge_all()

    if not opportunities:
        console.print(
            Panel("No scored opportunities found.", title="Nothing to Rate")
        )
        return

    table = Table(title="Top Opportunities")
    table.add_column("ID", style="cyan", justify="right")
    table.add_column("Title", style="bold")
    table.add_column("Score", justify="right", style="green")
    table.add_column("Status", style="yellow")

    for opp in opportunities:
        table.add_row(
            str(opp.id),
            opp.title or "(untitled)",
            f"{opp.overall_score:.1f}",
            opp.status or "new",
        )

    console.print(table)
    console.print()

    opp_id_str = click.prompt("Opportunity ID to rate (or 'q' to quit)", type=str)
    if opp_id_str.lower() == "q":
        return

    try:
        opp_id = int(opp_id_str)
    except ValueError:
        console.print("[red]Invalid ID.[/red]")
        return

    rating = click.prompt(
        "Rating (1=bad, 5=great)",
        type=click.IntRange(1, 5),
    )
    decision = click.prompt(
        "Decision",
        type=click.Choice(["pursue", "skip", "revisit"], case_sensitive=False),
    )
    notes = click.prompt("Notes (optional)", default="", show_default=False)

    try:
        feedback = tracker.record(opp_id, rating, decision, notes)
        console.print(
            Panel(
                f"Rating: {feedback.rating}/5\n"
                f"Decision: {feedback.decision}\n"
                f"Notes: {feedback.notes or '(none)'}",
                title=f"Feedback Recorded (id={feedback.id})",
                style="green",
            )
        )
    except (ValueError, LookupError) as exc:
        console.print(f"[red]Error: {exc}[/red]")
    except Exception:
        console.print("[red]Unexpected error recording feedback.[/red]")
        logger.exception("CLI rate command failed")


@feedback_cli.command("list")
def list_feedback():
    """Show all recorded feedback."""
    tracker = FeedbackTracker()

    try:
        all_feedback = tracker.get_all_feedback()
    except Exception:
        console.print("[red]Error loading feedback.[/red]")
        logger.exception("CLI list command failed")
        return

    if not all_feedback:
        console.print(Panel("No feedback recorded yet.", title="Feedback"))
        return

    table = Table(title="All Feedback")
    table.add_column("ID", style="cyan", justify="right")
    table.add_column("Opportunity", style="bold")
    table.add_column("Rating", justify="center")
    table.add_column("Decision", style="yellow")
    table.add_column("Notes")
    table.add_column("Date", style="dim")

    for fb in all_feedback:
        opp_title = "(unknown)"
        if fb.opportunity is not None:
            opp_title = fb.opportunity.title or "(untitled)"

        stars = "*" * fb.rating + " " * (5 - fb.rating)

        date_str = ""
        if fb.created_at is not None:
            date_str = fb.created_at.strftime("%Y-%m-%d %H:%M")

        table.add_row(
            str(fb.id),
            opp_title,
            stars,
            fb.decision or "",
            fb.notes or "",
            date_str,
        )

    console.print(table)


@feedback_cli.command()
def learn():
    """Run weight adjustment based on feedback."""
    learner = WeightLearner()

    try:
        new_weights = learner.adjust_weights()
    except RuntimeError as exc:
        console.print(f"[yellow]{exc}[/yellow]")
        return
    except Exception:
        console.print("[red]Error running weight adjustment.[/red]")
        logger.exception("CLI learn command failed")
        return

    table = Table(title="Updated Scoring Weights")
    table.add_column("Dimension", style="bold")
    table.add_column("Weight", justify="right", style="green")

    for dim, weight in sorted(new_weights.items()):
        table.add_row(dim, f"{weight:.4f}")

    console.print(table)
    console.print(
        Panel(
            f"Total: {sum(new_weights.values()):.4f}",
            title="Weight Sum",
            style="cyan",
        )
    )


@feedback_cli.command()
def weights():
    """Show current scoring weights."""
    learner = WeightLearner()

    try:
        current = learner.get_current_weights()
    except Exception:
        console.print("[red]Error loading weights.[/red]")
        logger.exception("CLI weights command failed")
        return

    if not current:
        console.print(Panel("No weights found. Run init_db first.", title="Weights"))
        return

    table = Table(title="Current Scoring Weights")
    table.add_column("Dimension", style="bold")
    table.add_column("Weight", justify="right", style="green")

    for dim, weight in sorted(current.items()):
        table.add_row(dim, f"{weight:.4f}")

    total = sum(current.values())
    console.print(table)
    console.print(
        Panel(f"Total: {total:.4f}", title="Weight Sum", style="cyan")
    )


@feedback_cli.command("reset-weights")
def reset_weights():
    """Reset all scoring weights to defaults (1.0 each)."""
    if not click.confirm("Reset all weights to 1.0?"):
        console.print("Cancelled.")
        return

    learner = WeightLearner()

    try:
        learner.reset_weights()
        console.print(
            Panel("All weights reset to 1.0", title="Weights Reset", style="green")
        )
    except Exception:
        console.print("[red]Error resetting weights.[/red]")
        logger.exception("CLI reset-weights command failed")
