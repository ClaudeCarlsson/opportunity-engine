"""Weekly markdown report generator."""

import logging
from datetime import datetime, timezone, timedelta
from pathlib import Path

from db.connection import get_session
from db.models import Opportunity, PipelineRun, CostLog, ExtractedPain, RawSignal
from sqlalchemy import func

import config

logger = logging.getLogger(__name__)


class MarkdownReportGenerator:
    """Generate weekly opportunity discovery reports in Markdown."""

    def __init__(self, output_dir: Path | None = None):
        self.output_dir = output_dir or config.REPORTS_DIR

    def generate(self, since: datetime | None = None) -> Path:
        """Generate a report for opportunities discovered since the given date."""
        if since is None:
            since = datetime.now(timezone.utc) - timedelta(days=7)

        report_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        filename = f"opportunity-report-{report_date}.md"
        filepath = self.output_dir / filename

        with get_session() as session:
            opportunities = (
                session.query(Opportunity)
                .filter(Opportunity.created_at >= since)
                .order_by(Opportunity.overall_score.desc())
                .all()
            )

            total_signals = session.query(func.count(RawSignal.id)).filter(
                RawSignal.scraped_at >= since
            ).scalar() or 0

            total_pains = session.query(func.count(ExtractedPain.id)).filter(
                ExtractedPain.extracted_at >= since
            ).scalar() or 0

            runs = (
                session.query(PipelineRun)
                .filter(PipelineRun.started_at >= since)
                .all()
            )

            total_cost = session.query(func.sum(CostLog.cost_usd)).filter(
                CostLog.created_at >= since
            ).scalar() or 0.0

            content = self._build_report(
                opportunities=opportunities,
                total_signals=total_signals,
                total_pains=total_pains,
                runs=runs,
                total_cost=total_cost,
                since=since,
                report_date=report_date,
            )

        filepath.write_text(content)
        logger.info(f"Report written to {filepath}")
        return filepath

    def _build_report(self, opportunities, total_signals, total_pains,
                      runs, total_cost, since, report_date) -> str:
        lines = []
        lines.append(f"# Opportunity Discovery Report — {report_date}")
        lines.append("")
        lines.append(f"**Period:** {since.strftime('%Y-%m-%d')} to {report_date}")
        lines.append("")

        # Summary
        lines.append("## Summary")
        lines.append("")
        lines.append(f"| Metric | Value |")
        lines.append(f"|--------|-------|")
        lines.append(f"| Raw Signals Scraped | {total_signals} |")
        lines.append(f"| Pain Points Extracted | {total_pains} |")
        lines.append(f"| Opportunities Identified | {len(opportunities)} |")
        lines.append(f"| Pipeline Runs | {len(runs)} |")
        lines.append(f"| Total AI Cost | ${total_cost:.2f} |")
        lines.append("")

        # Top opportunities
        top = [o for o in opportunities if o.overall_score >= 5.0]
        if top:
            lines.append("## Top Opportunities")
            lines.append("")
            for i, opp in enumerate(top[:10], 1):
                lines.append(f"### {i}. {opp.title}")
                lines.append("")
                lines.append(f"**Score:** {opp.overall_score:.1f}/10 | "
                           f"**Category:** {opp.category or 'Uncategorized'} | "
                           f"**Signals:** {opp.signal_count}")
                lines.append("")
                if opp.description:
                    lines.append(f"> {opp.description[:300]}")
                    lines.append("")
                lines.append("| Dimension | Score |")
                lines.append("|-----------|-------|")
                lines.append(f"| Pain | {opp.pain_score:.1f} |")
                lines.append(f"| Market | {opp.market_score:.1f} |")
                lines.append(f"| Feasibility | {opp.feasibility_score:.1f} |")
                lines.append(f"| Timing | {opp.timing_score:.1f} |")
                lines.append(f"| Monetization | {opp.monetization_score:.1f} |")
                lines.append("")

                if opp.ai_verdict:
                    lines.append(f"**AI Verdict:** {opp.ai_verdict[:200]}")
                    lines.append("")

                if opp.build_spec:
                    spec = opp.build_spec
                    if isinstance(spec, dict):
                        lines.append(f"**Suggested Product:** {spec.get('product_name', 'N/A')}")
                        if spec.get('tagline'):
                            lines.append(f"*{spec['tagline']}*")
                        lines.append("")

                lines.append("---")
                lines.append("")

        # Other opportunities
        others = [o for o in opportunities if o.overall_score < 5.0]
        if others:
            lines.append("## Other Opportunities")
            lines.append("")
            lines.append("| # | Title | Score | Category | Signals |")
            lines.append("|---|-------|-------|----------|---------|")
            for i, opp in enumerate(others[:20], 1):
                lines.append(f"| {i} | {opp.title} | {opp.overall_score:.1f} | "
                           f"{opp.category or '-'} | {opp.signal_count} |")
            lines.append("")

        # Pipeline run details
        if runs:
            lines.append("## Pipeline Runs")
            lines.append("")
            lines.append("| Start | Status | Signals | Pains | Opportunities | Cost |")
            lines.append("|-------|--------|---------|-------|---------------|------|")
            for run in runs:
                start = run.started_at.strftime("%Y-%m-%d %H:%M") if run.started_at else "-"
                lines.append(f"| {start} | {run.status} | {run.signals_scraped} | "
                           f"{run.pains_extracted} | {run.opportunities_created} | "
                           f"${run.total_cost_usd:.2f} |")
            lines.append("")

        lines.append("---")
        lines.append("*Generated by Opportunity Discovery Engine*")
        return "\n".join(lines)
