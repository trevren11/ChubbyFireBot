"""Deterministic pre-filters so obvious cases never hit the LLM."""

from __future__ import annotations

import re
from typing import Optional

from src.claude_session import ModerationDecision
from src.reddit_client import RedditItem
from src.removal_ids import REASON_RELEVANT, REASON_SPAM

_MILLION_RE = re.compile(
    r"(?:\$|nw\s*(?:of|is|:)?\s*)?(\d+(?:\.\d+)?)\s*(?:million|mil\b|mm\b|m\b)",
    re.IGNORECASE,
)
_THOUSAND_RE = re.compile(
    r"(?:\$|nw\s*(?:of|is|:)?\s*)(\d+(?:\.\d+)?)\s*(?:thousand|k\b)",
    re.IGNORECASE,
)
_WEEKLY_RE = re.compile(r"weekly\s+(discussion|thread)", re.IGNORECASE)
_HTTP_RE = re.compile(r"https?://", re.IGNORECASE)


def extract_net_worth_millions(text: str) -> Optional[float]:
    """Parse the first net-worth mention into millions of USD."""
    if not text:
        return None
    millions = _MILLION_RE.search(text)
    if millions:
        return float(millions.group(1))
    thousands = _THOUSAND_RE.search(text)
    if thousands:
        return float(thousands.group(1)) / 1000.0
    return None


def _combined_text(item: RedditItem) -> str:
    title = item.title or ""
    return f"{title}\n{item.body or ''}"


def _is_external_link(item: RedditItem) -> bool:
    url = (item.url or "").lower()
    if not url.startswith("http"):
        return False
    return "reddit.com" not in url and "redd.it" not in url


def prefilter_item(item: RedditItem) -> Optional[ModerationDecision]:
    """Return a high-confidence decision or None to defer to the LLM."""
    text = _combined_text(item)

    if item.content_type == "comment":
        if (
            _HTTP_RE.search(item.body or "")
            and item.account_age_days < 7
            and item.author_karma < 50
        ):
            return ModerationDecision(
                action="remove",
                confidence=0.96,
                reason="New low-karma account posting a promotional link",
                removal_reason_id=REASON_SPAM,
                source="prefilter",
            )
        return None

    if item.title and _WEEKLY_RE.search(item.title):
        return ModerationDecision(
            action="approve",
            confidence=0.99,
            reason="Mod weekly discussion thread",
            source="prefilter",
        )

    nw = extract_net_worth_millions(text)
    if nw is not None and nw < 1.5:
        return ModerationDecision(
            action="remove",
            confidence=0.95,
            reason=f"Stated NW ~${nw:.1f}M is below ChubbyFIRE range",
            removal_reason_id=REASON_RELEVANT,
            source="prefilter",
        )

    body = (item.body or "").strip()
    if _is_external_link(item) and len(body) < 80:
        return ModerationDecision(
            action="remove",
            confidence=0.93,
            reason="External link post with little ChubbyFIRE discussion",
            removal_reason_id=REASON_RELEVANT,
            source="prefilter",
        )

    return None
