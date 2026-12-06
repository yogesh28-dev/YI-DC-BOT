"""Message delete, edit, and bulk delete audit listeners (aud-mess)."""

from __future__ import annotations

from typing import List, Optional

import discord
from discord.ext import commands


class MessageEventsCog(commands.Cog):
    """Routes guild message deletion, edit, and bulk-delete events to aud-mess."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    def _should_ignore(self, guild: Optional[discord.Guild], channel_id: int, is_bot: bool) -> bool:
        if is_bot or guild is None:
            return True
        cfg = self.bot.config  # type: ignore[attr-defined]
        if cfg.guild_id is not None and guild.id != cfg.guild_id:
            return True
        # Never log deletions/edits inside SystemLogs channels to prevent recursion/noise.
        if channel_id in cfg.log_channels.as_registry().values():
            return True
        return False

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message) -> None:
        if self._should_ignore(
            message.guild,
            message.channel.id,
            getattr(message.author, "bot", False),
        ):
            return
        audit = getattr(self.bot, "audit", None)
        if audit is not None:
            await audit.mess.log_message_delete(message)

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if self._should_ignore(
            after.guild,
            after.channel.id,
            getattr(after.author, "bot", False),
        ):
            return
        audit = getattr(self.bot, "audit", None)
        if audit is not None:
            await audit.mess.log_message_edit(before, after)

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages: List[discord.Message]) -> None:
        if not messages:
            return
        sample = messages[0]
        if sample.guild is None:
            return
        if self._should_ignore(sample.guild, sample.channel.id, False):
            return
        audit = getattr(self.bot, "audit", None)
        if audit is not None and isinstance(sample.channel, discord.abc.GuildChannel):
            await audit.mess.log_bulk_delete(sample.channel, len(messages))


async def setup(bot: commands.Bot) -> None:
    """Register MessageEventsCog."""
    await bot.add_cog(MessageEventsCog(bot))

