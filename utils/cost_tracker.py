"""Track AI API costs and enforce budget limits."""

from datetime import datetime, timezone

import config
from db.connection import get_session
from db.models import CostLog

# Pricing per 1M tokens (as of early 2025 for Claude Sonnet)
MODEL_PRICING = {
    "claude-sonnet-4-20250514": {"input": 3.0, "output": 15.0},
    "claude-haiku-4-5-20251001": {"input": 0.80, "output": 4.0},
}

# Fallback pricing
DEFAULT_PRICING = {"input": 3.0, "output": 15.0}


class CostTracker:
    """Track API costs per pipeline run and enforce global budget."""

    def __init__(self, pipeline_run_id: int | None = None):
        self.pipeline_run_id = pipeline_run_id
        self._session_cost = 0.0

    def log_usage(self, model: str, input_tokens: int, output_tokens: int, purpose: str = "") -> float:
        pricing = MODEL_PRICING.get(model, DEFAULT_PRICING)
        cost = (input_tokens * pricing["input"] + output_tokens * pricing["output"]) / 1_000_000

        with get_session() as session:
            entry = CostLog(
                pipeline_run_id=self.pipeline_run_id,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost,
                purpose=purpose,
            )
            session.add(entry)

        self._session_cost += cost
        return cost

    def get_session_cost(self) -> float:
        return self._session_cost

    def get_total_cost(self) -> float:
        with get_session() as session:
            from sqlalchemy import func
            total = session.query(func.sum(CostLog.cost_usd)).scalar()
            return total or 0.0

    def check_budget(self) -> bool:
        """Return True if we're within budget."""
        return self.get_total_cost() < config.AI_COST_LIMIT_USD

    def remaining_budget(self) -> float:
        return max(0, config.AI_COST_LIMIT_USD - self.get_total_cost())
