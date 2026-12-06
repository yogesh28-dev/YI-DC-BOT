"""Discord invite and configurable URL link filter."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import FrozenSet, Optional, Set
from urllib.parse import urlparse

_DISCORD_INVITE_RE = re.compile(
    r"(?i)(?:https?://)?(?:www\.)?(?:discord\.gg|discord(?:app)?\.com/invite|dsc\.gg)/[A-Za-z0-9-]+"
)
_URL_RE = re.compile(r"(?i)\bhttps?://[^\s<>()]+")


@dataclass(frozen=True)
class LinkCheckResult:
    """Outcome of anti-link inspection."""

    blocked: bool
    reason: Optional[str] = None
    matched_text: Optional[str] = None


class AntiLinkDetector:
    """Blocks unauthorized Discord invites and optionally filters external URLs."""

    def __init__(
        self,
        *,
        block_invites: bool = True,
        allow_normal_urls: bool = True,
        exempt_channel_ids: Optional[FrozenSet[int]] = None,
        allowed_domains: Optional[Set[str]] = None,
        blocked_domains: Optional[Set[str]] = None,
    ) -> None:
        self.block_invites = block_invites
        self.allow_normal_urls = allow_normal_urls
        self.exempt_channel_ids: FrozenSet[int] = exempt_channel_ids or frozenset()
        self.allowed_domains: Set[str] = {d.lower() for d in (allowed_domains or set())}
        self.blocked_domains: Set[str] = {d.lower() for d in (blocked_domains or set())}

    def check_message(self, content: str, *, channel_id: int) -> LinkCheckResult:
        """Inspect text for unauthorized Discord invites or disallowed URLs."""
        if channel_id in self.exempt_channel_ids:
            return LinkCheckResult(blocked=False)

        invite_match = _DISCORD_INVITE_RE.search(content)
        if self.block_invites and invite_match:
            return LinkCheckResult(
                blocked=True,
                reason="Unauthorized Discord invite link",
                matched_text=invite_match.group(0),
            )

        for url_match in _URL_RE.finditer(content):
            raw_url = url_match.group(0)
            host = (urlparse(raw_url).hostname or "").lower()
            if not host:
                continue

            if any(host == dom or host.endswith(f".{dom}") for dom in self.blocked_domains):
                return LinkCheckResult(
                    blocked=True,
                    reason=f"Blocked domain: {host}",
                    matched_text=raw_url,
                )

            if not self.allow_normal_urls:
                is_allowed = any(host == dom or host.endswith(f".{dom}") for dom in self.allowed_domains)
                if not is_allowed:
                    return LinkCheckResult(
                        blocked=True,
                        reason=f"External URLs are not permitted in this channel ({host})",
                        matched_text=raw_url,
                    )

        return LinkCheckResult(blocked=False)

