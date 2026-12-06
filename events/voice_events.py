"""Voice state event listeners (aud-voice)."""

from __future__ import annotations

from typing import Optional

import discord
from discord.ext import commands


class VoiceEventsCog(commands.Cog):
    """Routes voice joins, leaves, switches, and server mute/deafen changes to aud-voice."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    def _is_target_guild(self, guild: Optional[discord.Guild]) -> bool:
        if guild is None:
            return False
        cfg = self.bot.config  # type: ignore[attr-defined]
        if cfg.guild_id is not None and guild.id != cfg.guild_id:
            return False
        return True

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if getattr(member, "bot", False) or not self._is_target_guild(member.guild):
            return

        audit = getattr(self.bot, "audit", None)
        if audit is None:
            return

        before_ch = before.channel
        after_ch = after.channel

        if before_ch is None and after_ch is not None:
            await audit.voice.log_voice_join(member, after_ch)  # type: ignore[arg-type]
        elif before_ch is not None and after_ch is None:
            await audit.voice.log_voice_leave(member, before_ch)  # type: ignore[arg-type]
        elif before_ch is not None and after_ch is not None and before_ch.id != after_ch.id:
            await audit.voice.log_voice_switch(member, before_ch, after_ch)  # type: ignore[arg-type]

        changes = []
        if before.mute != after.mute:
            changes.append(f"Server Mute: `{'Enabled' if after.mute else 'Disabled'}`")
        if before.deaf != after.deaf:
            changes.append(f"Server Deafen: `{'Enabled' if after.deaf else 'Disabled'}`")
        if changes:
            await audit.voice.log_server_voice_moderation(
                member,
                after_ch or before_ch,  # type: ignore[arg-type]
                "\n".join(changes),
            )


async def setup(bot: commands.Bot) -> None:
    """Register VoiceEventsCog."""
    await bot.add_cog(VoiceEventsCog(bot))

