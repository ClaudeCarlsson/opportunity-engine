"""Phase 2: Batch pain signal extraction from raw signals using Claude."""

import json
import logging

import anthropic

import config
from analysis.prompts import EXTRACTION_SYSTEM_PROMPT, EXTRACTION_USER_PROMPT
from db.connection import get_session
from db.models import RawSignal, ExtractedPain
from utils.cost_tracker import CostTracker
from utils.text_cleaner import sanitize_for_prompt

logger = logging.getLogger(__name__)

BATCH_SIZE = 10


def _parse_json_response(text: str) -> dict:
    """Parse JSON from Claude's response, handling markdown fences."""
    cleaned = text.strip()
    # Strip markdown code fences if present
    if cleaned.startswith("```"):
        first_newline = cleaned.index("\n")
        cleaned = cleaned[first_newline + 1:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()
    return json.loads(cleaned)


class PainExtractor:
    """Extract structured pain signals from raw posts via Claude."""

    def __init__(self, cost_tracker: CostTracker):
        self.cost_tracker = cost_tracker
        self.client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)

    def extract_batch(self, signals: list[RawSignal]) -> list[ExtractedPain]:
        """Extract pain points from a list of RawSignal objects.

        Signals are processed in batches of BATCH_SIZE. Each batch is sent to
        Claude for analysis. The resulting ExtractedPain objects are persisted
        to the database and returned.
        """
        all_pains: list[ExtractedPain] = []
        batches = [
            signals[i : i + BATCH_SIZE]
            for i in range(0, len(signals), BATCH_SIZE)
        ]

        logger.info(
            "Starting extraction: %d signals in %d batches",
            len(signals),
            len(batches),
        )

        for batch_idx, batch in enumerate(batches):
            if not self.cost_tracker.check_budget():
                logger.warning("Budget exhausted after batch %d", batch_idx)
                break

            try:
                pains = self._process_batch(batch, batch_idx)
                all_pains.extend(pains)
                logger.info(
                    "Batch %d/%d: extracted %d pains",
                    batch_idx + 1,
                    len(batches),
                    len(pains),
                )
            except Exception:
                logger.exception("Batch %d failed", batch_idx)

        logger.info("Extraction complete: %d total pains", len(all_pains))
        return all_pains

    def _process_batch(
        self, batch: list[RawSignal], batch_idx: int
    ) -> list[ExtractedPain]:
        """Send one batch of signals to Claude and persist results."""
        signals_text = self._format_signals(batch)
        user_prompt = EXTRACTION_USER_PROMPT.format(signals_batch=signals_text)

        response = self.client.messages.create(
            model=config.AI_MODEL,
            max_tokens=config.AI_MAX_TOKENS,
            system=EXTRACTION_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
        )

        # Track cost
        usage = response.usage
        self.cost_tracker.log_usage(
            model=config.AI_MODEL,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            purpose=f"extraction_batch_{batch_idx}",
        )

        # Parse response
        raw_text = response.content[0].text
        try:
            parsed = _parse_json_response(raw_text)
        except (json.JSONDecodeError, ValueError) as exc:
            logger.error(
                "Failed to parse extraction response for batch %d: %s",
                batch_idx,
                exc,
            )
            return []

        pain_list = parsed.get("pains", [])
        pains: list[ExtractedPain] = []

        with get_session() as session:
            for item in pain_list:
                signal_index = item.get("signal_index", 0)
                if signal_index < 0 or signal_index >= len(batch):
                    logger.warning(
                        "signal_index %d out of range for batch of %d, skipping",
                        signal_index,
                        len(batch),
                    )
                    continue

                source_signal = batch[signal_index]
                pain = ExtractedPain(
                    raw_signal_id=source_signal.id,
                    pain_description=item.get("pain_description", ""),
                    who=item.get("who", ""),
                    what_broken=item.get("what_broken", ""),
                    current_workaround=item.get("current_workaround", ""),
                    intensity=float(item.get("intensity", 0)),
                    frequency_indicator=item.get("frequency_indicator", "unknown"),
                    willingness_to_pay=float(item.get("willingness_to_pay", 0)),
                )
                session.add(pain)
                pains.append(pain)

            # Flush to assign IDs
            session.flush()

        return pains

    @staticmethod
    def _format_signals(batch: list[RawSignal]) -> str:
        """Format a batch of signals into numbered text for the prompt."""
        parts: list[str] = []
        for idx, signal in enumerate(batch):
            title = sanitize_for_prompt(signal.title or "", max_length=500)
            body = sanitize_for_prompt(signal.body or "", max_length=2000)
            source = signal.source or "unknown"
            parts.append(
                f"[Signal {idx}] (source: {source})\n"
                f"Title: {title}\n"
                f"Body: {body}\n"
            )
        return "\n".join(parts)
