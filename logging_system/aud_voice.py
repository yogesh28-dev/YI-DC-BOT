"""Audit logger for voice state changes (aud-voice)."""

from __future__ import annotations

from typing import Optional

import discord

from logging_system.base import AuditDispatcher, build_audit_embed


class VoiceAuditLogger:
    """Logs voice joins, leaves, channel switches, and server mute/deafen changes to aud-voice."""

    LOG_KEY = "aud-voice"

    def __init__(self, dispatcher: AuditDispatcher) -> None:
        self._dispatcher = dispatcher

    async def log_voice_join(self, member: discord.Member, channel: discord.VoiceChannel) -> bool:
        embed = build_audit_embed(
            event_type="Voice Channel Joined",
            color=discord.Color.green(),
            member_name=str(member),
            member_id=member.id,
            channel_display=f"{channel.name} (`{channel.id}`)",
            details=f"{member.mention} connected to voice channel **{channel.name}**.",
        )
        return await self._dispatcher.send_embed(
            self.LOG_KEY, embed, dedup_key=f"v_join:{member.id}:{channel.id}"
        )

    async def log_voice_leave(self, member: discord.Member, channel: discord.VoiceChannel) -> bool:
        embed = build_audit_embed(
            event_type="Voice Channel Left",
            color=discord.Color.orange(),
            member_name=str(member),
            member_id=member.id,
            channel_display=f"{channel.name} (`{channel.id}`)",
            details=f"{member.mention} disconnected from voice channel **{channel.name}**.",
        )
        return await self._dispatcher.send_embed(
            self.LOG_KEY, embed, dedup_key=f"v_leave:{member.id}:{channel.id}"
        )

    async def log_voice_switch(
        self,
        member: discord.Member,
        before_channel: discord.VoiceChannel,
        after_channel: discord.VoiceChannel,
    ) -> bool:
        embed = build_audit_embed(
            event_type="Voice Channel Switched",
            color=discord.Color.blurple(),
            member_name=str(member),
            member_id=member.id,
            channel_display=f"{after_channel.name} (`{after_channel.id}`)",
            details=(
                f"Moved from **{before_channel.name}** (`{before_channel.id}`) "
                f"to **{after_channel.name}** (`{after_channel.id}`)."
            ),
        )
        return await self._dispatcher.send_embed(
            self.LOG_KEY,
            embed,
            dedup_key=f"v_switch:{member.id}:{before_channel.id}->{after_channel.id}",
        )

    async def log_server_voice_moderation(
        self,
        member: discord.Member,
        channel: Optional[discord.abc.GuildChannel],
        action_details: str,
    ) -> bool:
        ch_display = f"{channel.name} (`{channel.id}`)" if channel else "Unknown"
        embed = build_audit_embed(
            event_type="Voice Moderation State Changed",
            color=discord.Color.gold(),
            member_name=str(member),
            member_id=member.id,
            channel_display=ch_display,
            details=action_details,
        )
        return await self._dispatcher.send_embed(
            self.LOG_KEY, embed, dedup_key=f"v_mod:{member.id}:{action_details}"
        )

