"""Cheap JSON model first, Grok (or configured escalate model) only when needed."""

from __future__ import annotations

import os
from typing import Optional

from src.claude_session import ModerationDecision, build_prompt
from src.decision_logger import Decision
from src.llm_client import DEFAULT_CHEAP_MODEL, DEFAULT_ESCALATE_MODEL, LlmClient, LlmError
from src.prefilter import prefilter_item
from src.reddit_client import RedditItem, RemovalReason
from src.thresholds import needs_escalation


class DecisionEngine:
    def __init__(
        self,
        llm_client: Optional[LlmClient] = None,
        cheap_model: Optional[str] = None,
        escalate_model: Optional[str] = None,
    ):
        self.llm = llm_client or LlmClient()
        self.cheap_model = cheap_model or os.getenv("DECISION_MODEL") or DEFAULT_CHEAP_MODEL
        self.escalate_model = (
            escalate_model or os.getenv("ESCALATE_MODEL") or DEFAULT_ESCALATE_MODEL
        )

    def get_decision(
        self,
        item: RedditItem,
        subreddit_rules: list,
        removal_reasons: list[RemovalReason],
        recent_decisions: list[Decision],
        prior_decision: Optional[Decision] = None,
        author_decisions: Optional[list[Decision]] = None,
    ) -> ModerationDecision:
        pre = prefilter_item(item)
        if pre is not None:
            return pre

        prompt = build_prompt(
            item=item,
            subreddit_rules=subreddit_rules,
            removal_reasons=removal_reasons,
            recent_decisions=recent_decisions,
            prior_decision=prior_decision,
            author_decisions=author_decisions,
        )

        try:
            cheap = ModerationDecision.from_dict(
                self.llm.complete_json(prompt=prompt, model=self.cheap_model)
            )
            cheap.source = "cheap"
        except LlmError as exc:
            return ModerationDecision(
                action="flag",
                confidence=0.3,
                reason=f"Decision API error: {exc}",
                source="error",
            )

        if not needs_escalation(cheap):
            return cheap

        escalate_prompt = (
            prompt
            + "\n\n## Escalation\nA cheaper model was uncertain. "
            + f"Its draft was {cheap.action} ({cheap.confidence:.0%}): {cheap.reason}\n"
            + "Make a final decision. Prefer approve or remove over flag unless truly ambiguous.\n"
        )
        try:
            final = ModerationDecision.from_dict(
                self.llm.complete_json(prompt=escalate_prompt, model=self.escalate_model)
            )
            final.source = "escalate"
            return final
        except LlmError as exc:
            cheap.source = "error"
            cheap.reason = f"{cheap.reason} (escalate failed: {exc})"
            return cheap
