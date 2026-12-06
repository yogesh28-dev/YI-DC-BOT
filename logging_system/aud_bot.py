"""Audit logger for bot lifecycle, command audits, AI failures, and internal errors (aud-bot)."""

from __future__ import annotations

from typing import Optional

import discord

from logging_system.base import AuditDispatcher, build_audit_embed


class BotAuditLogger:
    """Logs startup, shutdown, command executions/failures, config errors, and AI issues to aud-bot."""

    LOG_KEY = "aud-bot"

    def __init__(self, dispatcher: AuditDispatcher) -> None:
        self._dispatcher = dispatcher

    async def log_startup(self, bot_name: str, bot_id: Optional[int], guild_count: int) -> bool:
        embed = build_audit_embed(
            event_type="Bot Startup",
            color=discord.Color.green(),
            member_name=bot_name,
            member_id=bot_id,
            details=f"YOGESHH INDUSTRIES bot is online.\nConnected guilds: `{guild_count}`",
        )
        return await self._dispatcher.send_embed(self.LOG_KEY, embed, dedup_key=f"startup:{bot_id}")

    async def log_shutdown(self, bot_name: str, bot_id: Optional[int], reason: str = "Graceful shutdown") -> bool:
        embed = build_audit_embed(
            event_type="Bot Shutdown",
            color=discord.Color.dark_grey(),
            member_name=bot_name,
            member_id=bot_id,
            details=self._dispatcher.sanitize(reason),
        )
        return await self._dispatcher.send_embed(self.LOG_KEY, embed, dedup_key=f"shutdown:{bot_id}")

    async def log_command_usage(
        self,
        *,
        command_name: str,
        user_name: str,
        user_id: int,
        channel_display: str,
        success: bool,
        details: str,
    ) -> bool:
        status = "Succeeded" if success else "Failed"
        color = discord.Color.blue() if success else discord.Color.orange()
        embed = build_audit_embed(
            event_type=f"Command {status} • !{command_name}",
            color=color,
            member_name=user_name,
            member_id=user_id,
            channel_display=channel_display,
            details=self._dispatcher.sanitize(details),
        )
        return await self._dispatcher.send_embed(
            self.LOG_KEY,
            embed,
            dedup_key=f"cmd:{command_name}:{user_id}:{status}:{details[:30]}",
        )

    async def log_ai_failure(self, *, provider: str, error_summary: str, channel_display: Optional[str] = None) -> bool:
        embed = build_audit_embed(
            event_type="AI Service Failure",
            color=discord.Color.orange(),
            channel_display=channel_display,
            details=f"**Provider:** `{provider}`\n**Error:** {self._dispatcher.sanitize(error_summary)}",
        )
        return await self._dispatcher.send_embed(
            self.LOG_KEY, embed, dedup_key=f"ai_err:{provider}:{error_summary[:40]}"
        )

    async def log_internal_error(self, *, context: str, error_summary: str) -> bool:
        embed = build_audit_embed(
            event_type="Internal Exception",
            color=discord.Color.red(),
            details=f"**Context:** {context}\n**Error:** {self._dispatcher.sanitize(error_summary)}",
        )
        return await self._dispatcher.send_embed(
            self.LOG_KEY, embed, dedup_key=f"int_err:{context}:{error_summary[:40]}"
        )

