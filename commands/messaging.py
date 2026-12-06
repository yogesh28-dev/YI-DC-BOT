"""Management announcement command (!mess) for YOGESHH INDUSTRIES."""

from __future__ import annotations

import logging
from typing import Optional, Tuple

import discord
from discord.ext import commands

from utils.permissions import require_mess_permission
from utils.validators import (
    looks_like_channel_token,
    resolve_guild_text_channel,
    validate_outbound_message,
)

logger = logging.getLogger("yogeshh_bot.commands.messaging")


class MessagingCog(commands.Cog):
    """Provides authorized management announcement commands."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    def _parse_target_and_body(
        self,
        guild: discord.Guild,
        raw_input: str,
    ) -> Tuple[Optional[discord.TextChannel], str, Optional[str]]:
        """Parse optional leading channel token and message body.

        Returns (target_channel, body, error_message).
        """
        cfg = self.bot.config  # type: ignore[attr-defined]
        text = raw_input.strip()
        if not text:
            return None, "", "Please provide a message. Usage: `!mess [#channel] <message>`"

        parts = text.split(maxsplit=1)
        first_token = parts[0]

        resolved = resolve_guild_text_channel(guild, first_token)
        if resolved is not None:
            body = parts[1].strip() if len(parts) > 1 else ""
            if not body:
                return resolved, "", "Please provide message content after the target channel."
            return resolved, body, None

        if looks_like_channel_token(first_token):
            return None, "", f"Invalid or unknown target channel: `{first_token}`."

        default_id = cfg.text_channels.ANNOUNCEMENT
        default_channel = guild.get_channel(default_id)
        if not isinstance(default_channel, discord.TextChannel):
            return None, "", f"Default announcement channel (`{default_id}`) could not be found."

        return default_channel, text, None

    async def _log_attempt(
        self,
        ctx: commands.Context,
        *,
        success: bool,
        target_channel: Optional[discord.TextChannel],
        details: str,
    ) -> None:
        audit = getattr(self.bot, "audit", None)
        if audit is None:
            return
        channel_disp = (
            f"<#{target_channel.id}> (`{target_channel.id}`)"
            if target_channel is not None
            else f"<#{ctx.channel.id}> (`{ctx.channel.id}`)"
        )
        await audit.bot_log.log_command_usage(
            command_name="mess",
            user_name=str(ctx.author),
            user_id=ctx.author.id,
            channel_display=channel_disp,
            success=success,
            details=details,
        )

    @commands.command(name="mess")
    @commands.cooldown(rate=3, per=10.0, type=commands.BucketType.user)
    @require_mess_permission()
    async def mess_command(self, ctx: commands.Context, *, content: str = "") -> None:
        """Send an official message to a specified channel or default ANNOUNCEMENT channel."""
        assert ctx.guild is not None

        target_channel, body, parse_error = self._parse_target_and_body(ctx.guild, content)
        if parse_error or target_channel is None:
            msg = parse_error or "Unable to resolve target channel."
            await self._log_attempt(ctx, success=False, target_channel=target_channel, details=msg)
            await ctx.reply(f"Error: {msg}", mention_author=False)
            return

        validation = validate_outbound_message(body, allow_mass_mentions=False)
        if not validation.valid:
            err = validation.error or "Invalid message content."
            await self._log_attempt(ctx, success=False, target_channel=target_channel, details=err)
            await ctx.reply(f"Error: {err}", mention_author=False)
            return

        bot_member = getattr(ctx.guild, "me", None)
        if bot_member is not None:
            perms = target_channel.permissions_for(bot_member)
            if not (perms.view_channel and perms.send_messages):
                err = f"Bot lacks permission to view/send messages in <#{target_channel.id}>."
                await self._log_attempt(ctx, success=False, target_channel=target_channel, details=err)
                await ctx.reply(f"Error: {err}", mention_author=False)
                return

        try:
            await target_channel.send(
                validation.cleaned_content,
                allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True),
            )
        except (discord.Forbidden, discord.HTTPException) as exc:
            err = f"Discord API error delivering message to <#{target_channel.id}>: {exc}"
            logger.warning(err)
            await self._log_attempt(ctx, success=False, target_channel=target_channel, details=err)
            await ctx.reply(f"Error: Failed to deliver message ({exc}).", mention_author=False)
            return

        await self._log_attempt(
            ctx,
            success=True,
            target_channel=target_channel,
            details=f"Sent message ({len(validation.cleaned_content)} chars) to #{target_channel.name}.",
        )
        await ctx.reply(f"Message sent to <#{target_channel.id}>.", mention_author=False)

    @mess_command.error
    async def mess_command_error(self, ctx: commands.Context, error: commands.CommandError) -> None:
        """Log unauthorized or failed !mess attempts in aud-bot and inform user safely."""
        reason = str(error)
        await self._log_attempt(ctx, success=False, target_channel=None, details=f"Blocked/Error: {reason}")
        if isinstance(error, commands.CheckFailure):
            await ctx.reply("Access denied: Only Founder or Co-Founder can use `!mess`.", mention_author=False)
        elif isinstance(error, commands.CommandOnCooldown):
            await ctx.reply(
                f"Cooldown active. Try again in {error.retry_after:.1f}s.",
                mention_author=False,
            )
        else:
            await ctx.reply(f"Command failed: {reason}", mention_author=False)


async def setup(bot: commands.Bot) -> None:
    """Register MessagingCog."""
    await bot.add_cog(MessagingCog(bot))

