"""Tests for replaying logged decisions against a decide function."""

from pathlib import Path

from src.decision_logger import Decision, DecisionLogger
from src.eval_harness import replay_logged_decisions


class TestEvalHarness:
    def test_reports_agreement_with_human_overrides(self, temp_data_dir: Path):
        logger = DecisionLogger(temp_data_dir / "decisions.jsonl")
        logger.log(
            Decision(
                reddit_id="t3_a",
                content_type="post",
                author="a",
                action="remove",
                reason="spam",
                confidence=0.9,
                decided_by="bot",
            )
        )
        logger.log(
            Decision(
                reddit_id="t3_a",
                content_type="post",
                author="a",
                action="approve",
                reason="human kept it",
                confidence=1.0,
                decided_by="human",
            )
        )
        logger.log(
            Decision(
                reddit_id="t3_b",
                content_type="post",
                author="b",
                action="remove",
                reason="off topic",
                confidence=0.9,
                decided_by="bot",
            )
        )

        def decide(reddit_id: str) -> str:
            return "approve" if reddit_id == "t3_a" else "remove"

        stats = replay_logged_decisions(logger, decide)
        assert stats["compared"] == 2
        assert stats["agreed"] == 2
        assert stats["agreement_rate"] == 1.0

    def test_disagreement_is_counted(self, temp_data_dir: Path):
        logger = DecisionLogger(temp_data_dir / "decisions.jsonl")
        logger.log(
            Decision(
                reddit_id="t3_c",
                content_type="post",
                author="c",
                action="remove",
                reason="bot",
                confidence=0.9,
                decided_by="human",
            )
        )

        stats = replay_logged_decisions(logger, lambda _rid: "approve")
        assert stats["agreed"] == 0
        assert stats["agreement_rate"] == 0.0
