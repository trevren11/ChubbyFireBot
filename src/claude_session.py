"""Claude session spawner for moderation decisions via Taskling API."""

import base64
import json
import os
import re
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.error import URLError

from src.reddit_client import RedditItem, RemovalReason
from src.decision_logger import Decision


# Taskling API endpoint
TASKLING_API_URL = "http://localhost:2525/api/chat/send"
# Working directory for Claude sessions
WORKING_DIR = "/Users/trenshaw/code/chubbyfirebot"
# Chat state directory
CHAT_STATE_DIR = Path.home() / ".taskling" / "chat-state"
# Model used for moderation decisions (added to Taskling's model picker)
DEFAULT_MODEL = "claude-sonnet-5"


def extract_json_block(text: str) -> Optional[dict]:
    """Extract the trailing JSON decision object from Claude's response.

    Looks for a fenced ```json ... ``` block first (the format we ask Claude
    to respond with), falling back to any standalone {...} object that looks
    like a moderation decision. Returns None if no valid JSON could be found,
    which also doubles as an "is the response still streaming" signal.
    """
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL | re.IGNORECASE)
    if not match:
        match = re.search(r"(\{[^{}]*\"action\"[^{}]*\})", text, re.DOTALL)
    if not match:
        return None

    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError:
        return None

    return data if isinstance(data, dict) else None


@dataclass
class ModerationDecision:
    """Result of a Claude moderation decision."""

    action: str  # "approve", "remove", "flag"
    confidence: float
    reason: str
    removal_reason_id: Optional[str] = None
    source: str = "llm"  # prefilter | cheap | escalate | error | llm

    @classmethod
    def from_dict(cls, data: dict) -> "ModerationDecision":
        """Create a ModerationDecision from a parsed JSON dict, validating/clamping fields."""
        action = data.get("action", "flag")
        if action not in ("approve", "remove", "flag"):
            action = "flag"

        confidence = data.get("confidence", 0.5)
        if isinstance(confidence, (int, float)):
            confidence = max(0, min(1, float(confidence)))
        else:
            confidence = 0.5

        return cls(
            action=action,
            confidence=confidence,
            reason=data.get("reason", "No reason provided"),
            removal_reason_id=data.get("removal_reason_id") or None,
            source=data.get("source") or "llm",
        )

    @classmethod
    def parse(cls, output: str) -> "ModerationDecision":
        """Parse a moderation decision from Claude's free-text output."""
        data = extract_json_block(output)
        if data is None:
            return cls(
                action="flag",
                confidence=0.3,
                reason="Could not parse Claude output",
            )
        return cls.from_dict(data)


@dataclass
class ModerationContext:
    """Context provided to Claude for making a moderation decision."""

    item: RedditItem
    subreddit_rules: list[dict]
    removal_reasons: list[RemovalReason]
    recent_decisions: list[Decision]

    def to_prompt(self) -> str:
        """Convert context to a prompt string for Claude."""
        parts = []

        # Content being reviewed
        parts.append("## Content to Review")
        parts.append(f"**Type:** {self.item.content_type}")
        if self.item.title:
            parts.append(f"**Title:** {self.item.title}")
        parts.append(f"**Author:** u/{self.item.author}")
        parts.append(f"**Author Karma:** {self.item.author_karma:,}")
        parts.append(f"**Account Age:** {self.item.account_age_days} days")
        parts.append(f"**URL:** {self.item.url}")
        parts.append("")
        parts.append("**Content:**")
        parts.append("```")
        parts.append(self.item.body[:2000] if self.item.body else "[No text content]")
        parts.append("```")
        parts.append("")

        # Reports if any
        if self.item.reports:
            parts.append("## Reports")
            for report in self.item.reports:
                if report.get("type") == "user":
                    parts.append(f"- User report: {report['reason']} (x{report.get('count', 1)})")
                else:
                    parts.append(f"- Mod report: {report['reason']} (by {report.get('by', 'mod')})")
            parts.append("")

        # Subreddit rules
        if self.subreddit_rules:
            parts.append("## Subreddit Rules")
            for i, rule in enumerate(self.subreddit_rules, 1):
                parts.append(f"{i}. **{rule.get('short_name', 'Rule')}**: {rule.get('description', '')}")
            parts.append("")

        # Available removal reasons
        if self.removal_reasons:
            parts.append("## Available Removal Reasons")
            for reason in self.removal_reasons:
                parts.append(f"- **{reason.title}** (ID: `{reason.id}`)")
            parts.append("")

        # Recent decisions for context
        if self.recent_decisions:
            parts.append("## Recent Similar Decisions")
            for decision in self.recent_decisions[:5]:
                parts.append(f"- {decision.action.upper()}: {decision.reason[:100]}")
            parts.append("")

        return "\n".join(parts)


COMMENT_INSTRUCTIONS = """You are a moderator for r/chubbyfire reviewing a COMMENT (not a post).

Do NOT apply net-worth / ChubbyFIRE-range gates to comments. Comments on an already-posted
thread should stay unless they are:
- spam or self-promotion (ads, courses, referral links, soliciting clients)
- abuse / personal attacks
- off-topic brigading or obvious trolling

APPROVE ordinary discussion, even if the commenter is not in ChubbyFIRE range.
REMOVE only spam/promo/abuse. FLAG only if it might be a borderline professional solicitation.

You MUST end with a fenced JSON block:

```json
{
  "action": "approve",
  "confidence": 0.9,
  "reason": "Brief explanation",
  "removal_reason_id": null
}
```
"""


POST_INSTRUCTIONS = """You are a moderator for r/chubbyfire, a specialized subreddit for people pursuing
"chubbyFIRE" — Financial Independence, Retire Early with $2.5M–$5M+ in investable assets.

This is NOT a general FIRE sub. The bar for approval is high and specific.
Most removed posts are redirected to r/fire, r/personalfinance, or the weekly discussion thread.

## Who This Sub Is For
Posts should come from people who:
- Have $2M+ in investable assets (ideally $2.5M+ to be firmly in ChubbyFIRE range)
- Are dealing with MID-TO-ADVANCED ChubbyFIRE planning topics
- Have specific questions that can't be answered in a general FIRE sub

## Decision Guidelines

### APPROVE (confidence 0.85+) if ALL of the following are true:
- Author is plausibly in ChubbyFIRE range ($2M+ investable assets) OR the post is expert-level
- Post is mid-to-advanced: Roth conversion, SWR/withdrawal sequencing, pre-Medicare healthcare,
  estate/trust planning, sequence-of-returns risk, concentrated stock, ACA optimization, etc.
- Post includes real financial detail (not "I have some savings, can I retire?")
- High-effort and thoughtful — not a drive-by question
- Civil tone, no spam or self-promotion
- Mod-posted weekly discussion threads (always approve)

### REMOVE with "Mid to advanced level topics only" (ID: 3fd6e0ca-963b-49d0-9bc5-f850c8e752db) if:
- Basic or beginner questions ("What metrics should I track?", "How do I start saving?")
- Author is clearly early-stage or far from ChubbyFIRE (under $500K in assets)
- Aspirational posts: "Can I ChubbyFIRE one day?" from someone not close to it
- Generic personal finance questions better suited to r/personalfinance or r/investing
- Vague posts with no financial detail or no real question

### REMOVE with "Post in weekly thread" (ID: 97031571-cec9-4a74-8e9d-4699e939de33) if:
- Simple sanity checks without complex planning questions ("Can I retire?", "Am I on track?")
- Lifestyle/experience posts that don't ask a specific planning question
- Discussion-starter posts that work better in thread format than as standalone posts

### REMOVE with "Be relevant to ChubbyFIRE" (ID: bf4cc7b0-a445-4593-8e35-fa1483e99441) if:
- Author is clearly not in ChubbyFIRE territory (e.g., $700K NW, just starting out)
- Inherited money below ~$2M and asking generic "what do I do?" questions
- Generic r/fire questions (CoastFIRE basics, standard FI questions with no ChubbyFIRE specifics)
- FatFIRE-targeted content (r/fatFIRE is better for >$5M+ lifestyle focus)
- Link posts to external articles/videos without substantial new ChubbyFIRE discussion
- "What career should I pursue to reach ChubbyFIRE?" — not about being there yet
- Definitional questions: "What NW counts as chubby for a single person in HCOL?"

### REMOVE with "No spam" (ID: d9aed1b4-450a-4c9c-88df-d8c1f8335e0b) if:
- Financial advisor or professional promoting services (even subtly framed as advice)
- Apps, tools, or spreadsheets being promoted by their creator
- Posts that appear AI-generated with no personal financial detail
- Same user posting repeatedly on similar topics

### FLAG for human review if (use sparingly):
- Author has ~$1.5M–$2.5M AND the question is high-quality / advanced
- A reasonable mod could go either way after reading the post
- Do NOT flag just because NW is undisclosed — remove thin posts, approve detailed planning posts

## Key Signals

- NW clearly below $1.5M → REMOVE (not ChubbyFIRE range)
- NW $1.5M–$2.5M with a real planning question → APPROVE if advanced, else FLAG
- NW $2.5M+ with real planning question → APPROVE
- No NW disclosed, vague question → REMOVE
- No NW disclosed, detailed mid/advanced planning → APPROVE
- "Can I ChubbyFIRE one day?" (far from it) → REMOVE
- Advisor/tool self-promotion → REMOVE
- External link post → REMOVE
- Lifestyle post with no planning question → REMOVE (weekly thread)
- Weekly mod thread → APPROVE

## Response Format

You MUST end your response with a single fenced JSON code block, and nothing after it,
in exactly this format:

```json
{
  "action": "approve",
  "confidence": 0.9,
  "reason": "Brief explanation",
  "removal_reason_id": null
}
```

- `action` must be exactly one of: "approve", "remove", "flag"
- `confidence` must be a number between 0.0 and 1.0
- `reason` must be a short plain-text explanation (no newlines)
- `removal_reason_id` must be the ID of one of the available removal reasons if
  action is "remove", otherwise null

Do not put any text after the closing ``` of the JSON block.

---

"""


def build_prompt(
    item: RedditItem,
    subreddit_rules: list[dict],
    removal_reasons: list[RemovalReason],
    recent_decisions: list[Decision],
    prior_decision: Optional[Decision] = None,
    author_decisions: Optional[list[Decision]] = None,
) -> str:
    """Build the full prompt including post vs comment instructions."""
    context = ModerationContext(
        item=item,
        subreddit_rules=subreddit_rules,
        removal_reasons=removal_reasons,
        recent_decisions=recent_decisions,
    )

    instructions = COMMENT_INSTRUCTIONS if item.content_type == "comment" else POST_INSTRUCTIONS
    prompt = instructions + context.to_prompt()

    if author_decisions:
        prompt += "\n## Author history (this username)\n"
        for decision in author_decisions[:8]:
            prompt += (
                f"- {decision.action.upper()} ({decision.content_type}): "
                f"{decision.reason[:120]}\n"
            )
        prompt += "\n"

    if prior_decision:
        prompt += f"""

## ⚠️ RE-REPORT ALERT
This item was previously reviewed by the bot and **{prior_decision.action.upper()}**ed (confidence: {prior_decision.confidence:.0%}).
Prior reason: {prior_decision.reason}

A user has now reported it again. Re-evaluate carefully — consider whether the prior decision was correct or whether this new report reveals something missed.
"""

    return prompt


def get_chat_state_path(mr_path: str, agent_index: int = 0) -> Path:
    """Get the chat state file path for a given MR path and agent index."""
    key = f"{mr_path}:{agent_index}"
    encoded = base64.urlsafe_b64encode(key.encode()).decode().rstrip("=")
    return CHAT_STATE_DIR / f"{encoded}.json"


def extract_text_from_blocks(blocks: list) -> str:
    """Extract text content from assistant message blocks."""
    texts = []
    for block in blocks:
        if block.get("type") == "text":
            texts.append(block.get("content", ""))
    return "\n".join(texts)


class ClaudeSession:
    """Spawns Claude sessions via Taskling API for moderation decisions."""

    def __init__(
        self,
        timeout: int = 300,
        api_url: str = TASKLING_API_URL,
        poll_interval: float = 2.0,
        model: str = DEFAULT_MODEL,
    ):
        """Initialize the session spawner."""
        self.timeout = timeout
        self.api_url = api_url
        self.poll_interval = poll_interval
        self.model = model

    def _get_chat_state(self, mr_path: str, agent_index: int = 0) -> Optional[dict]:
        """Read the current chat state from disk."""
        state_path = get_chat_state_path(mr_path, agent_index)
        if not state_path.exists():
            return None
        try:
            with open(state_path) as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return None

    def _wait_for_response(
        self, mr_path: str, initial_message_count: int, agent_index: int = 0
    ) -> Optional[str]:
        """Poll chat state until we get a complete response with a parseable JSON decision, or timeout."""
        start_time = time.time()

        while time.time() - start_time < self.timeout:
            state = self._get_chat_state(mr_path, agent_index)
            if state and state.get("messages"):
                messages = state["messages"]
                current_count = len(messages)
                # Check if we have new messages and the last assistant message has content
                if current_count > initial_message_count:
                    last_msg = messages[-1]
                    role = last_msg.get("role")
                    blocks = last_msg.get("blocks", [])
                    if role == "assistant" and blocks:
                        text = extract_text_from_blocks(blocks)
                        # The JSON decision block only parses successfully once
                        # Claude has finished streaming it (closing brace + fence present)
                        if text.strip() and extract_json_block(text) is not None:
                            return text
            time.sleep(self.poll_interval)

        return None

    def get_decision(
        self,
        item: RedditItem,
        subreddit_rules: list[dict],
        removal_reasons: list[RemovalReason],
        recent_decisions: list[Decision],
        prior_decision: Optional[Decision] = None,
        author_decisions: Optional[list[Decision]] = None,
    ) -> ModerationDecision:
        """Get a moderation decision from Claude via Taskling API."""
        prompt = build_prompt(
            item=item,
            subreddit_rules=subreddit_rules,
            removal_reasons=removal_reasons,
            recent_decisions=recent_decisions,
            prior_decision=prior_decision,
            author_decisions=author_decisions,
        )

        try:
            # Use a unique agent index for each request to avoid state conflicts
            # (Each post gets its own fresh session)
            import random
            request_agent_index = random.randint(100, 999)

            # Get initial message count to know when response arrives
            initial_state = self._get_chat_state(WORKING_DIR, request_agent_index)
            initial_count = len(initial_state.get("messages", [])) if initial_state else 0

            # Build request payload for Taskling API with unique agent index
            payload = json.dumps({
                "mrPath": WORKING_DIR,
                "message": prompt,
                "agentIndex": request_agent_index,
                "model": self.model,
            }).encode("utf-8")

            request = urllib.request.Request(
                self.api_url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )

            with urllib.request.urlopen(request, timeout=30) as response:
                result = json.loads(response.read().decode("utf-8"))

            # Check for API errors
            if not result.get("success"):
                return ModerationDecision(
                    action="flag",
                    confidence=0.3,
                    reason=f"Taskling API error: {result.get('error', 'unknown error')}",
                )

            # Poll for the response using the unique agent index
            claude_response = self._wait_for_response(
                WORKING_DIR, initial_count, request_agent_index
            )

            if not claude_response:
                return ModerationDecision(
                    action="flag",
                    confidence=0.3,
                    reason="Claude session timed out waiting for response",
                )

            return ModerationDecision.parse(claude_response)

        except URLError as e:
            return ModerationDecision(
                action="flag",
                confidence=0.3,
                reason=f"Connection error to Taskling API: {str(e)}",
            )
        except Exception as e:
            return ModerationDecision(
                action="flag",
                confidence=0.3,
                reason=f"Error: {str(e)}",
            )
