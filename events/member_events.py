"""Member join, leave, and profile update events (Welcome, Goodbye, aud-mem)."""

from __future__ import annotations

import logging
import time
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Optional

import discord
from discord.ext import commands

logger = logging.getLogger("yogeshh_bot.events.member")


class MemberEventsCog(commands.Cog):
    """Handles member join/leave greetings and aud-mem profile/role auditing."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._dedup_cache: OrderedDict[str, float] = OrderedDict()
        self._dedup_ttl = 5.0

    def _is_duplicate_event(self, key: str) -> bool:
        now = time.monotonic()
        expired = [k for k, ts in self._dedup_cache.items() if now - ts > self._dedup_ttl]
        for k in expired:
            self._dedup_cache.pop(k, None)
        if key in self._dedup_cache:
            return True
        self._dedup_cache[key] = now
        while len(self._dedup_cache) > 256:
            self._dedup_cache.popitem(last=False)
        return False

    def _is_target_guild(self, guild: Optional[discord.Guild]) -> bool:
        if guild is None:
            return False
        configured_guild_id = getattr(self.bot.config, "guild_id", None)  # type: ignore[attr-defined]
        if configured_guild_id is not None and guild.id != configured_guild_id:
            return False
        return True

    async def _resolve_text_channel(self, channel_id: int) -> Optional[discord.abc.Messageable]:
        channel = self.bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(channel_id)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException, AttributeError, RuntimeError) as exc:
                logger.warning("Target channel %s unavailable: %s", channel_id, exc)
                return None
        if not hasattr(channel, "send"):
            logger.warning("Channel %s is not messageable.", channel_id)
            return None
        return channel  # type: ignore[return-value]

    def build_welcome_embed(self, member: discord.Member) -> discord.Embed:
        """Build a clean, informative welcome embed without spam or excessive pings."""
        cfg = self.bot.config  # type: ignore[attr-defined]
        embed = discord.Embed(
            title=f"Welcome to {cfg.server_name}",
            description=(
                f"Welcome, **{member.name}**! We are glad to have you at **{member.guild.name}**.\n\n"
                f"**Getting Started:**\n"
                f"• Read the server guidelines in <#{cfg.text_channels.RULES}>\n"
                f"• Watch updates in <#{cfg.text_channels.ANNOUNCEMENT}>\n"
                f"• Say hello and ask questions in <#{cfg.text_channels.SERVER_CHATS}>"
            ),
            color=discord.Color.from_rgb(46, 204, 113),
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(name="Member", value=f"{member.name}\nID: `{member.id}`", inline=True)
        embed.add_field(name="Server", value=member.guild.name, inline=True)
        if member.guild.member_count is not None:
            embed.add_field(name="Member Count", value=f"`#{member.guild.member_count}`", inline=True)
        avatar = getattr(member, "display_avatar", None)
        if avatar is not None and getattr(avatar, "url", None):
            embed.set_thumbnail(url=avatar.url)
        embed.set_footer(text=f"{cfg.server_name} • Official Onboarding")
        return embed

    def build_goodbye_embed(self, member: discord.Member) -> discord.Embed:
        """Build a clean, respectful goodbye embed."""
        cfg = self.bot.config  # type: ignore[attr-defined]
        embed = discord.Embed(
            title="Member Departed",
            description=f"**{member.name}** has left **{member.guild.name}**. Wishing them the very best ahead.",
            color=discord.Color.from_rgb(230, 126, 34),
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(name="Member", value=f"{member.name}\nID: `{member.id}`", inline=True)
        if member.guild.member_count is not None:
            embed.add_field(name="Remaining Members", value=f"`{member.guild.member_count}`", inline=True)
        embed.set_footer(text=f"{cfg.server_name} • Member Departures")
        return embed

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        if not self._is_target_guild(member.guild):
            return
        if self._is_duplicate_event(f"join:{member.guild.id}:{member.id}"):
            return

        cfg = self.bot.config  # type: ignore[attr-defined]
        welcome_channel = await self._resolve_text_channel(cfg.text_channels.WELCOME)
        if welcome_channel is not None:
            try:
                await welcome_channel.send(
                    embed=self.build_welcome_embed(member),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            except (discord.Forbidden, discord.HTTPException) as exc:
                logger.warning("Failed to send welcome message for %s: %s", member.id, exc)

        audit = getattr(self.bot, "audit", None)
        if audit is not None:
            await audit.mem.log_member_join(member)

        # Hook for Phase 7 join-pattern security monitor.
        security_monitor = getattr(self.bot, "security_monitor", None)
        if security_monitor is not None:
            await security_monitor.inspect_member_join(member)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        if not self._is_target_guild(member.guild):
            return
        if self._is_duplicate_event(f"leave:{member.guild.id}:{member.id}"):
            return

        cfg = self.bot.config  # type: ignore[attr-defined]
        byebye_channel = await self._resolve_text_channel(cfg.text_channels.BYEBYE)
        if byebye_channel is not None:
            try:
                await byebye_channel.send(
                    embed=self.build_goodbye_embed(member),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            except (discord.Forbidden, discord.HTTPException) as exc:
                logger.warning("Failed to send goodbye message for %s: %s", member.id, exc)

        audit = getattr(self.bot, "audit", None)
        if audit is not None:
            await audit.mem.log_member_leave(member)

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member) -> None:
        if not self._is_target_guild(after.guild):
            return
        audit = getattr(self.bot, "audit", None)
        if audit is None:
            return

        if before.nick != after.nick:
            await audit.mem.log_nickname_change(after, before.nick, after.nick)

        before_ids = {r.id: r for r in getattr(before, "roles", [])}
        after_ids = {r.id: r for r in getattr(after, "roles", [])}
        added = [role for rid, role in after_ids.items() if rid not in before_ids]
        removed = [role for rid, role in before_ids.items() if rid not in after_ids]

        if added or removed:
            await audit.mem.log_role_changes(after, added, removed)
            security_monitor = getattr(self.bot, "security_monitor", None)
            if security_monitor is not None:
                await security_monitor.inspect_role_update(after, added, removed)

        if before.timed_out_until != after.timed_out_until and before.nick == after.nick and not added and not removed:
            status = (
                f"Timed out until `{after.timed_out_until.isoformat()}`"
                if after.timed_out_until
                else "Timeout cleared"
            )
            await audit.mem.log_member_update(after, status)


async def setup(bot: commands.Bot) -> None:
    """Register the MemberEventsCog extension."""
    await bot.add_cog(MemberEventsCog(bot))
