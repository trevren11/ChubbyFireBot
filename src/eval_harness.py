"""Replay logged decisions against a candidate decide(reddit_id) -> action."""

from __future__ import annotations

from collections.abc import Callable

from src.decision_logger import DecisionLogger


def replay_logged_decisions(
    logger: DecisionLogger,
    decide: Callable[[str], str],
) -> dict:
    """Compare a model against the latest human (else latest bot) action per item."""
    latest: dict[str, str] = {}
    human: dict[str, str] = {}
    for decision in logger._read_all():
        latest[decision.reddit_id] = decision.action
        if decision.decided_by == "human":
            human[decision.reddit_id] = decision.action

    targets = {**latest, **human}
    compared = 0
    agreed = 0
    for reddit_id, expected in targets.items():
        predicted = decide(reddit_id)
        compared += 1
        if predicted == expected:
            agreed += 1

    return {
        "compared": compared,
        "agreed": agreed,
        "agreement_rate": (agreed / compared) if compared else 0.0,
    }
