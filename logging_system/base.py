"""Core embed formatting, sanitization, deduplication, and safe dispatch for SystemLogs."""

from __future__ import annotations

import logging
import re
import time
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Dict, Iterable, Optional, Tuple

import discord

from config import BotConfig

logger = logging.getLogger("yogeshh_bot.audit")

_SENSITIVE_PATTERNS = (
    re.compile(r"(?i)(token|api[_-]?key|secret|password)\s*[:=]\s*\S+"),
    re.compile(r"\b[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{20,}\b"),  # Discord token shape
    re.compile(r"\bAIza[0-9A-Za-z_-]{25,}\b"),  # Google API key shape
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
)


def sanitize_sensitive_text(text: str, secrets: Iterable[Optional[str]] = ()) -> str:
    """Redact credentials or secret patterns before writing any text to embeds or logs."""
    cleaned = text
    for secret in secrets:
        if secret and len(secret) >= 6:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    for pattern in _SENSITIVE_PATTERNS:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    return cleaned


def truncate_field(value: str, limit: int = 1000) -> str:
    """Safely truncate embed field values within Discord's 1024-char limit."""
    if len(value) <= limit:
        return value
    return value[: limit - 3] + "..."


def build_audit_embed(
    *,
    event_type: str,
    color: discord.Color,
    description: Optional[str] = None,
    member_name: Optional[str] = None,
    member_id: Optional[int] = None,
    channel_display: Optional[str] = None,
    moderator_name: Optional[str] = None,
    moderator_id: Optional[int] = None,
    details: Optional[str] = None,
    extra_fields: Optional[Iterable[Tuple[str, str, bool]]] = None,
    timestamp: Optional[datetime] = None,
) -> discord.Embed:
    """Create a standardized audit embed across all five SystemLogs channels."""
    ts = timestamp or datetime.now(timezone.utc)
    embed = discord.Embed(
        title=event_type[:256],
        description=truncate_field(description, 4000) if description else None,
        color=color,
        timestamp=ts,
    )

    if member_name is not None or member_id is not None:
        m_name = member_name or "Unknown"
        m_id = str(member_id) if member_id is not None else "N/A"
        embed.add_field(name="Member", value=f"{m_name}\nID: `{m_id}`", inline=True)

    if channel_display is not None:
        embed.add_field(name="Channel", value=truncate_field(channel_display), inline=True)

    if moderator_name is not None or moderator_id is not None:
        mod_name = moderator_name or "System"
        mod_id = str(moderator_id) if moderator_id is not None else "N/A"
        embed.add_field(name="Moderator", value=f"{mod_name}\nID: `{mod_id}`", inline=True)

    if details:
        embed.add_field(name="Action Details", value=truncate_field(details), inline=False)

    if extra_fields:
        for name, value, inline in extra_fields:
            embed.add_field(name=name[:256], value=truncate_field(value), inline=inline)

    embed.set_footer(text="YOGESHH INDUSTRIES • SystemLogs")
    return embed


class AuditDispatcher:
    """Thread/async-safe dispatcher routing audit embeds to extensible SystemLogs channels."""

    def __init__(
        self,
        bot: discord.Client,
        config: BotConfig,
        dedup_ttl_seconds: float = 5.0,
        dedup_max_entries: int = 512,
    ) -> None:
        self._bot = bot
        self._config = config
        self._registry: Dict[str, int] = dict(config.log_channels.as_registry())
        self._dedup_ttl = dedup_ttl_seconds
        self._dedup_max = dedup_max_entries
        self._recent_events: OrderedDict[str, float] = OrderedDict()

    @property
    def registry(self) -> Dict[str, int]:
        """Return a copy of the registered log channel keys and IDs."""
        return dict(self._registry)

    def register_channel(self, log_key: str, channel_id: int) -> None:
        """Register or override a logical audit channel key for future extensibility."""
        if channel_id <= 0:
            raise ValueError("Channel ID must be a positive integer.")
        self._registry[log_key] = channel_id

    def _is_duplicate(self, log_key: str, dedup_key: Optional[str]) -> bool:
        if not dedup_key:
            return False
        now = time.monotonic()
        composite = f"{log_key}:{dedup_key}"

        # Prune expired entries from the front.
        expired = [k for k, ts in self._recent_events.items() if now - ts > self._dedup_ttl]
        for k in expired:
            self._recent_events.pop(k, None)

        if composite in self._recent_events:
            return True

        self._recent_events[composite] = now
        while len(self._recent_events) > self._dedup_max:
            self._recent_events.popitem(last=False)
        return False

    def sanitize(self, text: str) -> str:
        """Sanitize text using configured runtime secrets."""
        return sanitize_sensitive_text(
            text,
            secrets=(self._config.discord_bot_token, self._config.ai.api_key),
        )

    async def _resolve_channel(self, channel_id: int) -> Optional[discord.abc.Messageable]:
        channel = self._bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self._bot.fetch_channel(channel_id)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException, AttributeError, RuntimeError) as exc:
                logger.warning("Audit channel %s unavailable: %s", channel_id, exc)
                return None

        if not hasattr(channel, "send"):
            logger.warning("Audit channel %s is not messageable.", channel_id)
            return None
        return channel  # type: ignore[return-value]

    async def send_embed(
        self,
        log_key: str,
        embed: discord.Embed,
        *,
        dedup_key: Optional[str] = None,
    ) -> bool:
        """Send an audit embed to the mapped channel. Returns True if sent, False otherwise."""
        channel_id = self._registry.get(log_key)
        if channel_id is None:
            logger.warning("Unregistered audit log key requested: %s", log_key)
            return False

        if self._is_duplicate(log_key, dedup_key):
            logger.debug("Suppressed duplicate audit event %s (%s)", log_key, dedup_key)
            return False

        channel = await self._resolve_channel(channel_id)
        if channel is None:
            return False

        try:
            await channel.send(embed=embed)
            return True
        except (discord.Forbidden, discord.HTTPException) as exc:
            logger.warning("Failed to send audit embed to %s (%s): %s", log_key, channel_id, exc)
            return False


class AuditHub:
    """Aggregates all five specialized audit loggers behind a single bot attribute."""

    def __init__(self, bot: discord.Client, config: BotConfig) -> None:
        from logging_system.aud_bot import BotAuditLogger
        from logging_system.aud_mem import MemberAuditLogger
        from logging_system.aud_mess import MessageAuditLogger
        from logging_system.aud_sec import SecurityAuditLogger
        from logging_system.aud_voice import VoiceAuditLogger

        self.dispatcher = AuditDispatcher(bot, config)
        self.mem = MemberAuditLogger(self.dispatcher)
        self.mess = MessageAuditLogger(self.dispatcher)
        self.voice = VoiceAuditLogger(self.dispatcher)
        self.sec = SecurityAuditLogger(self.dispatcher)
        self.bot_log = BotAuditLogger(self.dispatcher)
