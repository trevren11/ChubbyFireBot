"""Split confidence gates: easier to auto-remove spam than to auto-approve."""

from src.claude_session import ModerationDecision

APPROVE_THRESHOLD = 0.90
REMOVE_THRESHOLD = 0.80
PREFILTER_THRESHOLD = 0.70


def should_auto_action(decision: ModerationDecision) -> bool:
    """Whether the bot should act on Reddit without a human click."""
    if decision.action == "flag":
        return False
    if getattr(decision, "source", None) == "prefilter":
        return decision.confidence >= PREFILTER_THRESHOLD
    if decision.action == "approve":
        return decision.confidence >= APPROVE_THRESHOLD
    if decision.action == "remove":
        return decision.confidence >= REMOVE_THRESHOLD
    return False


def needs_escalation(decision: ModerationDecision) -> bool:
    """Cheap-model results that should be re-checked by the escalate model."""
    if decision.action == "flag":
        return True
    return not should_auto_action(decision)
