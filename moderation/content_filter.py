"""Configurable word-boundary content moderation filter."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Optional


@dataclass(frozen=True)
class ContentCheckResult:
    """Outcome of prohibited content evaluation."""

    flagged: bool
    matched_word: Optional[str] = None
    reason: Optional[str] = None


class ContentFilter:
    """Word-boundary matcher for configurable prohibited words to avoid substring false positives."""

    def check_message(self, content: str, prohibited_words: Iterable[str]) -> ContentCheckResult:
        """Return flagged=True if any configured prohibited word matches on a word boundary."""
        text = content.strip()
        if not text:
            return ContentCheckResult(flagged=False)

        for word in prohibited_words:
            term = word.strip().lower()
            if not term:
                continue
            pattern = re.compile(rf"(?i)(?<!\w){re.escape(term)}(?!\w)")
            if pattern.search(text):
                return ContentCheckResult(
                    flagged=True,
                    matched_word=term,
                    reason=f"Prohibited term detected (`{term}`)",
                )

        return ContentCheckResult(flagged=False)

