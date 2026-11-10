"""Apply a moderation decision to Reddit and (only for flags) Discord."""

from __future__ import annotations

from src.claude_session import ModerationDecision
from src.decision_logger import Decision
from src.reddit_client import RedditItem
from src.removal_ids import DEFAULT_REMOVAL_COMMENT, REMOVAL_COMMENTS
from src.thresholds import should_auto_action


async def apply_and_notify(
    *,
    item: RedditItem,
    decision: ModerationDecision,
    reddit,
    discord,
    logger,
    removal_reasons: list,
    dry_run: bool,
    prior_decision=None,
    results,
) -> None:
    auto = should_auto_action(decision)

    if decision.action == "approve" and auto:
        results.approved += 1
        if not dry_run:
            reddit.approve(item.reddit_id)
    elif decision.action == "remove" and auto:
        results.removed += 1
        if not dry_run:
            reddit.remove(item.reddit_id, reason_id=decision.removal_reason_id)
            comment = REMOVAL_COMMENTS.get(
                decision.removal_reason_id or "", DEFAULT_REMOVAL_COMMENT
            )
            try:
                reddit.leave_removal_comment(item.reddit_id, comment)
            except Exception as exc:
                print(f"Removal comment failed for {item.reddit_id}: {exc}")
    else:
        results.flagged += 1

    if not auto:
        try:
            await discord.send_moderation_message(
                item=item,
                bot_decision=decision.action,
                confidence=decision.confidence,
                reason=decision.reason,
                removal_reasons=removal_reasons,
                dry_run=dry_run,
                decision_logger=logger,
                auto_actioned=False,
                prior_decision=prior_decision,
            )
        except Exception:
            from src.discord_bot import send_bot_message

            send_bot_message(
                item=item,
                bot_decision=decision.action,
                confidence=decision.confidence,
                reason=decision.reason,
                dry_run=dry_run,
                decision_logger=logger,
                auto_actioned=False,
                prior_decision=prior_decision,
            )

    logger.log(
        Decision(
            reddit_id=item.reddit_id,
            content_type=item.content_type,
            author=item.author,
            action=decision.action,
            reason=decision.reason,
            confidence=decision.confidence,
            decided_by="bot",
            removal_reason_id=decision.removal_reason_id,
        )
    )
