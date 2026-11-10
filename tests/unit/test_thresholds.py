"""Tests for split auto-action thresholds."""

from src.claude_session import ModerationDecision
from src.thresholds import should_auto_action


class TestShouldAutoAction:
    def test_approve_requires_90(self):
        assert should_auto_action(ModerationDecision("approve", 0.90, "ok")) is True
        assert should_auto_action(ModerationDecision("approve", 0.89, "ok")) is False

    def test_remove_requires_80(self):
        assert should_auto_action(ModerationDecision("remove", 0.80, "spam")) is True
        assert should_auto_action(ModerationDecision("remove", 0.79, "spam")) is False

    def test_flag_never_auto_actions(self):
        assert should_auto_action(ModerationDecision("flag", 0.99, "unsure")) is False

    def test_prefilter_source_auto_acts_at_lower_confidence(self):
        decision = ModerationDecision(
            action="remove",
            confidence=0.75,
            reason="NW too low",
            source="prefilter",
        )
        assert should_auto_action(decision) is True
