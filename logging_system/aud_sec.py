"""Audit logger for moderation actions and security events (aud-sec)."""

from __future__ import annotations

from typing import Optional

import discord

from logging_system.base import AuditDispatcher, build_audit_embed


class SecurityAuditLogger:
    """Logs warnings, timeouts, kicks, bans, unbans, and suspicious activity to aud-sec."""

    LOG_KEY = "aud-sec"

    def __init__(self, dispatcher: AuditDispatcher) -> None:
        self._dispatcher = dispatcher

    async def log_moderation_action(
        self,
        *,
        action: str,
        target_name: str,
        target_id: int,
        moderator_name: str,
        moderator_id: int,
        reason: str,
        channel_display: Optional[str] = None,
        extra_details: Optional[str] = None,
        color: Optional[discord.Color] = None,
    ) -> bool:
        safe_reason = self._dispatcher.sanitize(reason)
        details = f"**Action:** {action}\n**Reason:** {safe_reason}"
        if extra_details:
            details += f"\n**Details:** {self._dispatcher.sanitize(extra_details)}"

        embed = build_audit_embed(
            event_type=f"Moderation • {action}",
            color=color or discord.Color.dark_red(),
            member_name=target_name,
            member_id=target_id,
            channel_display=channel_display,
            moderator_name=moderator_name,
            moderator_id=moderator_id,
            details=details,
        )
        dedup = f"mod:{action}:{target_id}:{moderator_id}:{safe_reason[:40]}"
        return await self._dispatcher.send_embed(self.LOG_KEY, embed, dedup_key=dedup)

    async def log_security_alert(
        self,
        *,
        event_type: str,
        details: str,
        member_name: Optional[str] = None,
        member_id: Optional[int] = None,
        channel_display: Optional[str] = None,
        severity_color: Optional[discord.Color] = None,
    ) -> bool:
        safe_details = self._dispatcher.sanitize(details)
        embed = build_audit_embed(
            event_type=f"Security • {event_type}",
            color=severity_color or discord.Color.red(),
            member_name=member_name,
            member_id=member_id,
            channel_display=channel_display,
            details=safe_details,
        )
        return await self._dispatcher.send_embed(
            self.LOG_KEY, embed, dedup_key=f"sec:{event_type}:{member_id}:{safe_details[:40]}"
        )

