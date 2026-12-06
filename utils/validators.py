"""Validation helpers for commands, channel resolution, and mass-mention protection."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

import discord

_CHANNEL_MENTION_RE = re.compile(r"^<#(\d+)>$")
_ROLE_MENTION_RE = re.compile(r"<@&\d+>")
_MASS_PING_RE = re.compile(r"(?i)(?:@everyone|@here)")


@dataclass(frozen=True)
class MessageValidationResult:
    """Validation outcome for outbound bot-authored messages."""

    valid: bool
    cleaned_content: str
    error: Optional[str] = None


def contains_mass_mention(content: str) -> bool:
    """Return True if text contains @everyone, @here, or role mentions."""
    return bool(_MASS_PING_RE.search(content) or _ROLE_MENTION_RE.search(content))


def validate_outbound_message(content: str, *, allow_mass_mentions: bool = False) -> MessageValidationResult:
    """Validate text length, emptiness, and mass-mention rules for !mess."""
    cleaned = content.strip()
    if not cleaned:
        return MessageValidationResult(False, "", "Message content cannot be empty.")

    if len(cleaned) > 2000:
        return MessageValidationResult(
            False, "", f"Message exceeds Discord's 2000 character limit ({len(cleaned)} characters)."
        )

    if not allow_mass_mentions and contains_mass_mention(cleaned):
        return MessageValidationResult(
            False,
            "",
            "Unauthorized mass mentions (`@everyone`, `@here`, or role mentions) are not allowed.",
        )

    return MessageValidationResult(True, cleaned)


def resolve_guild_text_channel(
    guild: discord.Guild,
    token: str,
) -> Optional[discord.TextChannel]:
    """Resolve a <#id>, numeric ID, or #name / name into a guild TextChannel."""
    raw = token.strip()
    mention_match = _CHANNEL_MENTION_RE.match(raw)
    if mention_match:
        channel_id = int(mention_match.group(1))
        ch = guild.get_channel(channel_id)
        return ch if isinstance(ch, discord.TextChannel) else None

    if raw.isdigit():
        ch = guild.get_channel(int(raw))
        return ch if isinstance(ch, discord.TextChannel) else None

    name_lookup = raw.lstrip("#").lower()
    if not name_lookup:
        return None
    for ch in getattr(guild, "text_channels", []):
        if ch.name.lower() == name_lookup:
            return ch
    return None


def looks_like_channel_token(token: str) -> bool:
    """Return True if the token looks like an explicit channel reference."""
    raw = token.strip()
    return bool(_CHANNEL_MENTION_RE.match(raw) or raw.startswith("#"))

