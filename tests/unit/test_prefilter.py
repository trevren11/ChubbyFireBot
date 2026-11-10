"""Tests for deterministic pre-filters (no LLM)."""

from src.prefilter import extract_net_worth_millions, prefilter_item
from src.reddit_client import RedditItem
from src.removal_ids import REASON_RELEVANT, REASON_SPAM, REASON_WEEKLY


def _item(**overrides) -> RedditItem:
    data = dict(
        reddit_id="t3_test",
        content_type="post",
        title="Planning question",
        body="I have $3.2M investable and need ACA vs early Medicare advice.",
        author="user",
        author_karma=2000,
        account_age_days=400,
        url="https://www.reddit.com/r/chubbyfire/comments/x",
        reports=[],
        created_utc=1700000000,
    )
    data.update(overrides)
    return RedditItem(**data)


class TestExtractNetWorth:
    def test_parses_dollar_millions(self):
        assert extract_net_worth_millions("NW $2.5M investable") == 2.5

    def test_parses_thousands(self):
        assert extract_net_worth_millions("net worth is $700k") == 0.7

    def test_parses_million_word(self):
        assert extract_net_worth_millions("about 17 million net worth") == 17.0

    def test_returns_none_when_absent(self):
        assert extract_net_worth_millions("how do I start saving?") is None


class TestPrefilterItem:
    def test_weekly_thread_is_approved(self):
        decision = prefilter_item(_item(title="Weekly Discussion Thread — July 3"))
        assert decision is not None
        assert decision.action == "approve"
        assert decision.confidence >= 0.95

    def test_low_nw_is_removed_as_not_relevant(self):
        decision = prefilter_item(
            _item(title="Can I ChubbyFIRE?", body="I have $400k and a 401k, am I close?")
        )
        assert decision is not None
        assert decision.action == "remove"
        assert decision.removal_reason_id == REASON_RELEVANT
        assert decision.confidence >= 0.9

    def test_external_link_with_thin_body_is_removed(self):
        decision = prefilter_item(
            _item(
                title="Interesting article",
                body="Thoughts?",
                url="https://example.com/fatfire-blog",
            )
        )
        assert decision is not None
        assert decision.action == "remove"
        assert decision.removal_reason_id == REASON_RELEVANT

    def test_new_account_promo_comment_is_spam(self):
        decision = prefilter_item(
            _item(
                reddit_id="t1_spam",
                content_type="comment",
                title=None,
                body="Check my free course https://buy-my-thing.example",
                author_karma=4,
                account_age_days=2,
            )
        )
        assert decision is not None
        assert decision.action == "remove"
        assert decision.removal_reason_id == REASON_SPAM

    def test_normal_planning_post_is_not_prefiltered(self):
        assert prefilter_item(_item()) is None

    def test_401k_mention_is_not_treated_as_net_worth(self):
        assert (
            prefilter_item(_item(title="401k vs brokerage at $3M", body="Rollover timing?"))
            is None
        )

    def test_civil_comment_is_not_prefiltered(self):
        assert (
            prefilter_item(
                _item(
                    reddit_id="t1_ok",
                    content_type="comment",
                    title=None,
                    body="Have you modeled ACA cliff at $3.1M?",
                    author_karma=800,
                    account_age_days=200,
                )
            )
            is None
        )

    def test_weekly_reason_constant_exists(self):
        assert REASON_WEEKLY
