"""Known r/chubbyfire removal-reason IDs (from subreddit mod settings)."""

REASON_MID_ADVANCED = "3fd6e0ca-963b-49d0-9bc5-f850c8e752db"
REASON_WEEKLY = "97031571-cec9-4a74-8e9d-4699e939de33"
REASON_RELEVANT = "bf4cc7b0-a445-4593-8e35-fa1483e99441"
REASON_SPAM = "d9aed1b4-450a-4c9c-88df-d8c1f8335e0b"

REMOVAL_COMMENTS = {
    REASON_MID_ADVANCED: (
        "Removed: this looks like a beginner / general FIRE question. "
        "r/chubbyfire is for mid-to-advanced planning once you're already in range. "
        "Try r/Fire or r/personalfinance."
    ),
    REASON_WEEKLY: (
        "Removed: this fits the weekly discussion thread better than a standalone post."
    ),
    REASON_RELEVANT: (
        "Removed: this doesn't look like a ChubbyFIRE-range planning post "
        "($2.5M–$5M investable, mid/advanced topic). "
        "r/Fire, r/fatFIRE, or r/personalfinance may be a better fit."
    ),
    REASON_SPAM: "Removed: this looks like spam or self-promotion.",
}

DEFAULT_REMOVAL_COMMENT = (
    "Removed by automod. If this was a mistake, send a modmail and we'll take a look."
)
