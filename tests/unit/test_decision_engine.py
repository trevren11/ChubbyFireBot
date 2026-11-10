"""Tests for cheap-model then Grok escalation decision engine."""

from unittest.mock import MagicMock

from src.claude_session import ModerationDecision
from src.decision_engine import DecisionEngine
from src.decision_logger import Decision
from src.reddit_client import RedditItem


def _item(**overrides) -> RedditItem:
    data = dict(
        reddit_id="t3_eng",
        content_type="post",
        title="Roth conversion ladder at $3.1M",
        body="Need sequencing help with a taxable brokerage.",
        author="planner",
        author_karma=4000,
        account_age_days=800,
        url="https://www.reddit.com/r/chubbyfire/comments/x",
        reports=[],
        created_utc=1700000000,
    )
    data.update(overrides)
    return RedditItem(**data)


class TestDecisionEngine:
    def test_returns_prefilter_without_calling_llm(self):
        llm = MagicMock()
        engine = DecisionEngine(llm_client=llm, cheap_model="grok-4-fast", escalate_model="grok-4")
        decision = engine.get_decision(
            item=_item(title="Weekly Discussion Thread"),
            subreddit_rules=[],
            removal_reasons=[],
            recent_decisions=[],
        )
        assert decision.action == "approve"
        assert decision.source == "prefilter"
        llm.complete_json.assert_not_called()

    def test_uses_cheap_model_when_confident(self):
        llm = MagicMock()
        llm.complete_json.return_value = {
            "action": "approve",
            "confidence": 0.93,
            "reason": "Advanced planning, in range",
            "removal_reason_id": None,
        }
        engine = DecisionEngine(llm_client=llm, cheap_model="grok-4-fast", escalate_model="grok-4")
        decision = engine.get_decision(
            item=_item(),
            subreddit_rules=[],
            removal_reasons=[],
            recent_decisions=[],
        )
        assert decision.action == "approve"
        assert decision.source == "cheap"
        assert llm.complete_json.call_count == 1
        assert llm.complete_json.call_args.kwargs["model"] == "grok-4-fast"

    def test_escalates_when_cheap_model_flags(self):
        llm = MagicMock()
        llm.complete_json.side_effect = [
            {"action": "flag", "confidence": 0.4, "reason": "unclear NW", "removal_reason_id": None},
            {
                "action": "remove",
                "confidence": 0.88,
                "reason": "Beginner CoastFIRE, not chubby",
                "removal_reason_id": "bf4cc7b0-a445-4593-8e35-fa1483e99441",
            },
        ]
        engine = DecisionEngine(llm_client=llm, cheap_model="grok-4-fast", escalate_model="grok-4")
        decision = engine.get_decision(
            item=_item(title="Am I on track?", body="I make 80k and save 15%."),
            subreddit_rules=[],
            removal_reasons=[],
            recent_decisions=[],
        )
        assert decision.action == "remove"
        assert decision.source == "escalate"
        assert llm.complete_json.call_count == 2
        assert llm.complete_json.call_args.kwargs["model"] == "grok-4"

    def test_includes_author_history_in_prompt(self):
        llm = MagicMock()
        llm.complete_json.return_value = {
            "action": "approve",
            "confidence": 0.94,
            "reason": "ok",
            "removal_reason_id": None,
        }
        engine = DecisionEngine(llm_client=llm, cheap_model="grok-4-fast", escalate_model="grok-4")
        history = [
            Decision(
                reddit_id="t3_old",
                content_type="post",
                author="planner",
                action="remove",
                reason="FatFIRE lifestyle",
                confidence=0.9,
                decided_by="bot",
            )
        ]
        engine.get_decision(
            item=_item(),
            subreddit_rules=[],
            removal_reasons=[],
            recent_decisions=[],
            author_decisions=history,
        )
        prompt = llm.complete_json.call_args.kwargs["prompt"]
        assert "planner" in prompt
        assert "FatFIRE" in prompt or "remove" in prompt.lower()

    def test_comment_prompt_is_not_nw_gated(self):
        llm = MagicMock()
        llm.complete_json.return_value = {
            "action": "approve",
            "confidence": 0.92,
            "reason": "On-topic comment",
            "removal_reason_id": None,
        }
        engine = DecisionEngine(llm_client=llm, cheap_model="grok-4-fast", escalate_model="grok-4")
        engine.get_decision(
            item=_item(
                reddit_id="t1_c",
                content_type="comment",
                title=None,
                body="Have you looked at ACA cliffs?",
            ),
            subreddit_rules=[],
            removal_reasons=[],
            recent_decisions=[],
        )
        prompt = llm.complete_json.call_args.kwargs["prompt"]
        assert "comment" in prompt.lower()
        assert "spam" in prompt.lower() or "self-promo" in prompt.lower()

    def test_falls_back_to_flag_when_llm_errors(self):
        from src.llm_client import LlmError

        llm = MagicMock()
        llm.complete_json.side_effect = LlmError("nope")
        engine = DecisionEngine(llm_client=llm, cheap_model="grok-4-fast", escalate_model="grok-4")
        decision = engine.get_decision(
            item=_item(),
            subreddit_rules=[],
            removal_reasons=[],
            recent_decisions=[],
        )
        assert decision.action == "flag"
        assert decision.source == "error"
