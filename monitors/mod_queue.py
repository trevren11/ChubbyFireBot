"""Mod queue monitor - checks reported posts and comments."""

from dataclasses import dataclass

from src.actions import apply_and_notify
from src.reddit_client import RedditClient, RedditItem
from src.discord_bot import DiscordBot
from src.decision_logger import DecisionLogger


@dataclass
class MonitorResults:
    """Results from a monitor run."""

    processed: int = 0
    approved: int = 0
    removed: int = 0
    flagged: int = 0
    skipped: int = 0
    errors: int = 0


class ModQueueMonitor:
    """Monitor for the Reddit mod queue."""

    def __init__(
        self,
        reddit_client: RedditClient,
        discord_bot: DiscordBot,
        claude_session,
        decision_logger: DecisionLogger,
        dry_run: bool = False,
    ):
        """Initialize the mod queue monitor."""
        self.reddit = reddit_client
        self.discord = discord_bot
        self.claude = claude_session
        self.logger = decision_logger
        self.dry_run = dry_run

    async def run(self, limit: int = 100) -> dict:
        """Run the mod queue check."""
        results = MonitorResults()

        removal_reasons = self.reddit.get_removal_reasons()
        subreddit_rules = self.reddit.get_subreddit_rules()
        recent_decisions = self.logger.get_recent(limit=5)

        items = self.reddit.get_mod_queue(limit=limit)

        for item in items:
            try:
                await self._process_item(
                    item=item,
                    removal_reasons=removal_reasons,
                    subreddit_rules=subreddit_rules,
                    recent_decisions=recent_decisions,
                    results=results,
                )
            except Exception as e:
                results.errors += 1
                print(f"Error processing {item.reddit_id}: {e}")

        return {
            "processed": results.processed,
            "approved": results.approved,
            "removed": results.removed,
            "flagged": results.flagged,
            "skipped": results.skipped,
            "errors": results.errors,
        }

    async def _process_item(
        self,
        item: RedditItem,
        removal_reasons: list,
        subreddit_rules: list,
        recent_decisions: list,
        results: MonitorResults,
    ) -> None:
        results.processed += 1

        prior_decision = self.logger.get_by_id(item.reddit_id)
        author_decisions = [
            d for d in self.logger.get_by_author(item.author) if d.reddit_id != item.reddit_id
        ]

        decision = self.claude.get_decision(
            item=item,
            subreddit_rules=subreddit_rules,
            removal_reasons=removal_reasons,
            recent_decisions=recent_decisions,
            prior_decision=prior_decision,
            author_decisions=author_decisions,
        )

        await apply_and_notify(
            item=item,
            decision=decision,
            reddit=self.reddit,
            discord=self.discord,
            logger=self.logger,
            removal_reasons=removal_reasons,
            dry_run=self.dry_run,
            prior_decision=prior_decision,
            results=results,
        )
