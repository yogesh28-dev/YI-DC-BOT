"""Sliding-window flood and repeated-message detection."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Deque, Dict, Optional, Tuple


@dataclass(frozen=True)
class SpamCheckResult:
    """Outcome of an anti-spam evaluation."""

    triggered: bool
    reason: Optional[str] = None
    strike_count: int = 0
    on_cooldown: bool = False


class AntiSpamDetector:
    """Detects message flooding and repeated identical messages with per-user cooldowns."""

    def __init__(
        self,
        *,
        max_messages: int = 5,
        window_seconds: int = 6,
        repeat_threshold: int = 3,
        cooldown_seconds: int = 10,
    ) -> None:
        self.max_messages = max_messages
        self.window_seconds = window_seconds
        self.repeat_threshold = repeat_threshold
        self.cooldown_seconds = cooldown_seconds

        self._timestamps: Dict[Tuple[int, int], Deque[float]] = defaultdict(deque)
        self._recent_contents: Dict[Tuple[int, int], Deque[Tuple[float, str]]] = defaultdict(deque)
        self._last_punished: Dict[Tuple[int, int], float] = {}
        self._strikes: Dict[Tuple[int, int], int] = defaultdict(int)

    def check_message(
        self,
        guild_id: int,
        user_id: int,
        content: str,
        *,
        now: Optional[float] = None,
    ) -> SpamCheckResult:
        """Evaluate a message for flood or repetition spam."""
        ts = now if now is not None else time.monotonic()
        key = (guild_id, user_id)

        # Prune timestamps outside the sliding window.
        ts_queue = self._timestamps[key]
        while ts_queue and ts - ts_queue[0] > self.window_seconds:
            ts_queue.popleft()
        ts_queue.append(ts)

        # Normalize content for repetition checks (ignore empty/1-char messages to reduce false positives).
        normalized = " ".join(content.strip().lower().split())
        content_queue = self._recent_contents[key]
        repeat_window = max(self.window_seconds * 2, 12)
        while content_queue and ts - content_queue[0][0] > repeat_window:
            content_queue.popleft()
        if len(normalized) >= 2:
            content_queue.append((ts, normalized))

        flood_triggered = len(ts_queue) > self.max_messages
        repeat_count = (
            sum(1 for _, msg in content_queue if msg == normalized)
            if len(normalized) >= 2
            else 0
        )
        repeat_triggered = repeat_count >= self.repeat_threshold

        if not flood_triggered and not repeat_triggered:
            return SpamCheckResult(triggered=False)

        last_action = self._last_punished.get(key)
        if last_action is not None and (ts - last_action) < self.cooldown_seconds:
            return SpamCheckResult(
                triggered=True,
                reason="Flood/repeat cooldown active",
                strike_count=self._strikes[key],
                on_cooldown=True,
            )

        self._last_punished[key] = ts
        self._strikes[key] += 1
        reason = (
            f"Message flooding ({len(ts_queue)} messages in {self.window_seconds}s)"
            if flood_triggered
            else f"Repeated identical message ({repeat_count} times)"
        )
        return SpamCheckResult(
            triggered=True,
            reason=reason,
            strike_count=self._strikes[key],
            on_cooldown=False,
        )

    def reset_user(self, guild_id: int, user_id: int) -> None:
        """Clear tracked history and strikes for a user."""
        key = (guild_id, user_id)
        self._timestamps.pop(key, None)
        self._recent_contents.pop(key, None)
        self._last_punished.pop(key, None)
        self._strikes.pop(key, None)

