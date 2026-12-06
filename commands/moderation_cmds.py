"""Moderation commands for YOGESHH INDUSTRIES (MOD, Co-Founder, Founder)."""

from __future__ import annotations

import logging
import re
from datetime import timedelta
from typing import Optional

import discord
from discord.ext import commands

from utils.permissions import (
    PermissionAction,
    evaluate_member_permission,
    require_management,
    require_moderation,
)

logger = logging.getLogger("yogeshh_bot.commands.moderation")

_DURATION_RE = re.compile(r"^(\d+)\s*([smhd])$", re.IGNORECASE)
_MAX_TIMEOUT = timedelta(days=28)
_MIN_TIMEOUT = timedelta(seconds=10)


def parse_duration(raw: str) -> Optional[timedelta]:
    """Parse compact duration strings like '30s', '10m', '2h', '1d'."""
    match = _DURATION_RE.match(raw.strip())
    if not match:
        return None
    amount = int(match.group(1))
    unit = match.group(2).lower()
    if amount <= 0:
        return None
    if unit == "s":
        return timedelta(seconds=amount)
    if unit == "m":
        return timedelta(minutes=amount)
    if unit == "h":
        return timedelta(hours=amount)
    if unit == "d":
        return timedelta(days=amount)
    return None


def validate_moderation_target(
    ctx: commands.Context,
    target: discord.Member,
) -> Optional[str]:
    """Validate actor and bot role hierarchy against a moderation target.

    Returns an error string if invalid, or None if permitted.
    """
    assert ctx.guild is not None
    assert isinstance(ctx.author, discord.Member)

    if target.id == ctx.author.id:
        return "You cannot run moderation actions on yourself."

    if ctx.bot.user is not None and target.id == ctx.bot.user.id:
        return "You cannot target the bot with moderation actions."

    if target.id == ctx.guild.owner_id:
        return "You cannot moderate the server owner."

    bot_cfg = getattr(ctx.bot, "config", None)
    if bot_cfg is not None:
        target_is_founder = evaluate_member_permission(
            target, PermissionAction.OWNER_ONLY, bot_cfg.roles, guild_id_restriction=bot_cfg.guild_id
        ).allowed
        actor_is_founder = evaluate_member_permission(
            ctx.author, PermissionAction.OWNER_ONLY, bot_cfg.roles, guild_id_restriction=bot_cfg.guild_id
        ).allowed
        if target_is_founder and not actor_is_founder:
            return "Only the Founder can moderate another Founder."

    if ctx.author.id != ctx.guild.owner_id:
        if getattr(target, "top_role", None) is not None and getattr(ctx.author, "top_role", None) is not None:
            if target.top_role >= ctx.author.top_role:
                return "Hierarchy error: target member has an equal or higher role than you."

    bot_member = getattr(ctx.guild, "me", None)
    if bot_member is not None and getattr(bot_member, "top_role", None) is not None:
        if getattr(target, "top_role", None) is not None and target.top_role >= bot_member.top_role:
            return "Hierarchy error: target member has an equal or higher role than the bot."

    return None


class ModerationCommandsCog(commands.Cog):
    """Provides role-verified moderation and filter management commands."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def _record_and_audit(
        self,
        ctx: commands.Context,
        *,
        action: str,
        target_name: str,
        target_id: int,
        reason: str,
        extra_details: Optional[str] = None,
        color: Optional[discord.Color] = None,
    ) -> None:
        assert ctx.guild is not None
        db = getattr(self.bot, "db", None)
        if db is not None and db.is_connected:
            await db.record_mod_action(
                guild_id=ctx.guild.id,
                target_user_id=target_id,
                moderator_id=ctx.author.id,
                action=action.lower(),
                reason=reason,
                details=extra_details,
            )

        audit = getattr(self.bot, "audit", None)
        if audit is not None:
            await audit.sec.log_moderation_action(
                action=action,
                target_name=target_name,
                target_id=target_id,
                moderator_name=str(ctx.author),
                moderator_id=ctx.author.id,
                reason=reason,
                channel_display=f"<#{ctx.channel.id}> (`{ctx.channel.id}`)",
                extra_details=extra_details,
                color=color,
            )

    def _require_reason(self, reason: str) -> Optional[str]:
        cleaned = reason.strip()
        return cleaned if cleaned else None

    @commands.command(name="warn")
    @commands.cooldown(rate=5, per=10.0, type=commands.BucketType.user)
    @require_moderation()
    async def warn_cmd(self, ctx: commands.Context, member: discord.Member, *, reason: str = "") -> None:
        """Issue a persistent warning to a member."""
        assert ctx.guild is not None
        err = validate_moderation_target(ctx, member)
        if err:
            await ctx.reply(f"Error: {err}", mention_author=False)
            return

        cleaned_reason = self._require_reason(reason)
        if cleaned_reason is None:
            await ctx.reply("Error: A reason is required. Usage: `!warn @member <reason>`", mention_author=False)
            return

        db = self.bot.db  # type: ignore[attr-defined]
        warn_id = await db.add_warning(ctx.guild.id, member.id, ctx.author.id, cleaned_reason)
        total = await db.count_active_warnings(ctx.guild.id, member.id)

        await self._record_and_audit(
            ctx,
            action="Warn",
            target_name=str(member),
            target_id=member.id,
            reason=cleaned_reason,
            extra_details=f"Warning ID: `{warn_id}` | Active warnings: `{total}`",
            color=discord.Color.gold(),
        )
        await ctx.reply(
            f"Warned **{member}** (`{member.id}`). Case `#{warn_id}` • Active warnings: `{total}`.\nReason: {cleaned_reason}",
            mention_author=False,
        )

    @commands.command(name="warnings")
    @commands.cooldown(rate=5, per=10.0, type=commands.BucketType.user)
    @require_moderation()
    async def warnings_cmd(self, ctx: commands.Context, member: discord.Member) -> None:
        """Display active warning history for a member."""
        assert ctx.guild is not None
        db = self.bot.db  # type: ignore[attr-defined]
        records = await db.get_warnings(ctx.guild.id, member.id, active_only=True)
        if not records:
            await ctx.reply(f"**{member}** has no active warnings.", mention_author=False)
            return

        lines = []
        for row in records[:10]:
            lines.append(
                f"`#{row['id']}` • {row['reason']} (Mod ID: `{row['moderator_id']}` • `{row['created_at'][:10]}`)"
            )
        embed = discord.Embed(
            title=f"Active Warnings • {member}",
            description="\n".join(lines),
            color=discord.Color.gold(),
        )
        embed.set_footer(text=f"Total active warnings: {len(records)}")
        await ctx.reply(embed=embed, mention_author=False)

    @commands.command(name="clearwarnings")
    @commands.cooldown(rate=2, per=15.0, type=commands.BucketType.user)
    @require_management()
    async def clearwarnings_cmd(self, ctx: commands.Context, member: discord.Member, *, reason: str = "") -> None:
        """Clear all active warnings for a member (Founder / Co-Founder only)."""
        assert ctx.guild is not None
        cleaned_reason = self._require_reason(reason) or "Cleared by management"
        db = self.bot.db  # type: ignore[attr-defined]
        cleared = await db.clear_warnings(ctx.guild.id, member.id)
        await self._record_and_audit(
            ctx,
            action="Clear Warnings",
            target_name=str(member),
            target_id=member.id,
            reason=cleaned_reason,
            extra_details=f"Cleared `{cleared}` active warnings.",
            color=discord.Color.green(),
        )
        await ctx.reply(f"Cleared `{cleared}` active warning(s) for **{member}**.", mention_author=False)

    @commands.command(name="timeout")
    @commands.cooldown(rate=5, per=10.0, type=commands.BucketType.user)
    @require_moderation()
    async def timeout_cmd(
        self, ctx: commands.Context, member: discord.Member, duration: str, *, reason: str = ""
    ) -> None:
        """Timeout a member for a compact duration (e.g. 10m, 1h, 1d)."""
        assert ctx.guild is not None
        err = validate_moderation_target(ctx, member)
        if err:
            await ctx.reply(f"Error: {err}", mention_author=False)
            return

        delta = parse_duration(duration)
        if delta is None or delta < _MIN_TIMEOUT or delta > _MAX_TIMEOUT:
            await ctx.reply(
                "Error: Invalid duration. Use `10s` to `28d` (e.g., `10m`, `2h`, `1d`).",
                mention_author=False,
            )
            return

        cleaned_reason = self._require_reason(reason)
        if cleaned_reason is None:
            await ctx.reply(
                "Error: A reason is required. Usage: `!timeout @member <duration> <reason>`",
                mention_author=False,
            )
            return

        try:
            await member.timeout(delta, reason=f"{ctx.author}: {cleaned_reason}")
        except (discord.Forbidden, discord.HTTPException) as exc:
            await ctx.reply(f"Error: Failed to timeout member ({exc}).", mention_author=False)
            return

        await self._record_and_audit(
            ctx,
            action="Timeout",
            target_name=str(member),
            target_id=member.id,
            reason=cleaned_reason,
            extra_details=f"Duration: `{duration}`",
            color=discord.Color.orange(),
        )
        await ctx.reply(
            f"Timed out **{member}** for `{duration}`.\nReason: {cleaned_reason}",
            mention_author=False,
        )

    @commands.command(name="untimeout")
    @commands.cooldown(rate=5, per=10.0, type=commands.BucketType.user)
    @require_moderation()
    async def untimeout_cmd(self, ctx: commands.Context, member: discord.Member, *, reason: str = "") -> None:
        """Remove an active timeout from a member."""
        assert ctx.guild is not None
        err = validate_moderation_target(ctx, member)
        if err:
            await ctx.reply(f"Error: {err}", mention_author=False)
            return

        cleaned_reason = self._require_reason(reason)
        if cleaned_reason is None:
            await ctx.reply(
                "Error: A reason is required. Usage: `!untimeout @member <reason>`",
                mention_author=False,
            )
            return

        try:
            await member.timeout(None, reason=f"{ctx.author}: {cleaned_reason}")
        except (discord.Forbidden, discord.HTTPException) as exc:
            await ctx.reply(f"Error: Failed to remove timeout ({exc}).", mention_author=False)
            return

        await self._record_and_audit(
            ctx,
            action="Untimeout",
            target_name=str(member),
            target_id=member.id,
            reason=cleaned_reason,
            color=discord.Color.green(),
        )
        await ctx.reply(f"Removed timeout from **{member}**.\nReason: {cleaned_reason}", mention_author=False)

    @commands.command(name="kick")
    @commands.cooldown(rate=3, per=10.0, type=commands.BucketType.user)
    @require_moderation()
    async def kick_cmd(self, ctx: commands.Context, member: discord.Member, *, reason: str = "") -> None:
        """Kick a member from the server."""
        assert ctx.guild is not None
        err = validate_moderation_target(ctx, member)
        if err:
            await ctx.reply(f"Error: {err}", mention_author=False)
            return

        cleaned_reason = self._require_reason(reason)
        if cleaned_reason is None:
            await ctx.reply("Error: A reason is required. Usage: `!kick @member <reason>`", mention_author=False)
            return

        try:
            await member.kick(reason=f"{ctx.author}: {cleaned_reason}")
        except (discord.Forbidden, discord.HTTPException) as exc:
            await ctx.reply(f"Error: Failed to kick member ({exc}).", mention_author=False)
            return

        await self._record_and_audit(
            ctx,
            action="Kick",
            target_name=str(member),
            target_id=member.id,
            reason=cleaned_reason,
            color=discord.Color.red(),
        )
        await ctx.reply(f"Kicked **{member}** (`{member.id}`).\nReason: {cleaned_reason}", mention_author=False)

    @commands.command(name="ban")
    @commands.cooldown(rate=3, per=15.0, type=commands.BucketType.user)
    @require_moderation()
    async def ban_cmd(self, ctx: commands.Context, member: discord.Member, *, reason: str = "") -> None:
        """Ban a member from the server."""
        assert ctx.guild is not None
        err = validate_moderation_target(ctx, member)
        if err:
            await ctx.reply(f"Error: {err}", mention_author=False)
            return

        cleaned_reason = self._require_reason(reason)
        if cleaned_reason is None:
            await ctx.reply("Error: A reason is required. Usage: `!ban @member <reason>`", mention_author=False)
            return

        try:
            await member.ban(reason=f"{ctx.author}: {cleaned_reason}", delete_message_seconds=0)
        except (discord.Forbidden, discord.HTTPException) as exc:
            await ctx.reply(f"Error: Failed to ban member ({exc}).", mention_author=False)
            return

        await self._record_and_audit(
            ctx,
            action="Ban",
            target_name=str(member),
            target_id=member.id,
            reason=cleaned_reason,
            color=discord.Color.dark_red(),
        )
        await ctx.reply(f"Banned **{member}** (`{member.id}`).\nReason: {cleaned_reason}", mention_author=False)

    @commands.command(name="unban")
    @commands.cooldown(rate=3, per=15.0, type=commands.BucketType.user)
    @require_moderation()
    async def unban_cmd(self, ctx: commands.Context, user_ref: str, *, reason: str = "") -> None:
        """Unban a user by numeric ID or exact username."""
        assert ctx.guild is not None
        cleaned_reason = self._require_reason(reason)
        if cleaned_reason is None:
            await ctx.reply(
                "Error: A reason is required. Usage: `!unban <user_id_or_name> <reason>`",
                mention_author=False,
            )
            return

        target_user: Optional[discord.User] = None
        try:
            async for ban_entry in ctx.guild.bans():
                if user_ref.isdigit() and ban_entry.user.id == int(user_ref):
                    target_user = ban_entry.user
                    break
                if str(ban_entry.user).lower() == user_ref.lower() or ban_entry.user.name.lower() == user_ref.lower():
                    target_user = ban_entry.user
                    break
        except (discord.Forbidden, discord.HTTPException) as exc:
            await ctx.reply(f"Error: Could not query ban list ({exc}).", mention_author=False)
            return

        if target_user is None:
            await ctx.reply(f"Error: No banned user matching `{user_ref}` was found.", mention_author=False)
            return

        try:
            await ctx.guild.unban(target_user, reason=f"{ctx.author}: {cleaned_reason}")
        except (discord.Forbidden, discord.HTTPException) as exc:
            await ctx.reply(f"Error: Failed to unban user ({exc}).", mention_author=False)
            return

        await self._record_and_audit(
            ctx,
            action="Unban",
            target_name=str(target_user),
            target_id=target_user.id,
            reason=cleaned_reason,
            color=discord.Color.green(),
        )
        await ctx.reply(
            f"Unbanned **{target_user}** (`{target_user.id}`).\nReason: {cleaned_reason}",
            mention_author=False,
        )

    @commands.command(name="purge")
    @commands.cooldown(rate=3, per=10.0, type=commands.BucketType.user)
    @require_moderation()
    async def purge_cmd(self, ctx: commands.Context, amount: int, *, reason: str = "Channel cleanup") -> None:
        """Bulk-delete 1 to 100 recent messages in the current text channel."""
        assert ctx.guild is not None
        if not isinstance(ctx.channel, discord.TextChannel):
            await ctx.reply("Error: `!purge` can only be used in a server text channel.", mention_author=False)
            return

        if amount < 1 or amount > 100:
            await ctx.reply("Error: Amount must be between `1` and `100`.", mention_author=False)
            return

        cleaned_reason = self._require_reason(reason) or "Channel cleanup"
        try:
            deleted = await ctx.channel.purge(limit=amount + 1)
        except (discord.Forbidden, discord.HTTPException) as exc:
            await ctx.reply(f"Error: Failed to purge messages ({exc}).", mention_author=False)
            return

        deleted_count = max(len(deleted) - 1, 0)
        audit = getattr(self.bot, "audit", None)
        if audit is not None:
            await audit.mess.log_bulk_delete(ctx.channel, deleted_count, moderator=ctx.author)  # type: ignore[arg-type]

        await self._record_and_audit(
            ctx,
            action="Purge",
            target_name=f"#{ctx.channel.name}",
            target_id=ctx.channel.id,
            reason=cleaned_reason,
            extra_details=f"Deleted `{deleted_count}` messages in <#{ctx.channel.id}>.",
            color=discord.Color.dark_orange(),
        )
        await ctx.send(f"Purged `{deleted_count}` messages. Reason: {cleaned_reason}", delete_after=5.0)

    @commands.command(name="lock")
    @commands.cooldown(rate=3, per=10.0, type=commands.BucketType.user)
    @require_moderation()
    async def lock_cmd(
        self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None, *, reason: str = ""
    ) -> None:
        """Lock a text channel so @everyone cannot send messages."""
        assert ctx.guild is not None
        target_ch = channel or (ctx.channel if isinstance(ctx.channel, discord.TextChannel) else None)
        if target_ch is None:
            await ctx.reply("Error: Please specify a valid text channel.", mention_author=False)
            return

        cleaned_reason = self._require_reason(reason)
        if cleaned_reason is None:
            await ctx.reply("Error: A reason is required. Usage: `!lock [#channel] <reason>`", mention_author=False)
            return

        overwrite = target_ch.overwrites_for(ctx.guild.default_role)
        overwrite.send_messages = False
        try:
            await target_ch.set_permissions(
                ctx.guild.default_role,
                overwrite=overwrite,
                reason=f"{ctx.author}: {cleaned_reason}",
            )
        except (discord.Forbidden, discord.HTTPException) as exc:
            await ctx.reply(f"Error: Failed to lock channel ({exc}).", mention_author=False)
            return

        await self._record_and_audit(
            ctx,
            action="Channel Lock",
            target_name=f"#{target_ch.name}",
            target_id=target_ch.id,
            reason=cleaned_reason,
            color=discord.Color.red(),
        )
        await ctx.reply(f"Locked <#{target_ch.id}>.\nReason: {cleaned_reason}", mention_author=False)

    @commands.command(name="unlock")
    @commands.cooldown(rate=3, per=10.0, type=commands.BucketType.user)
    @require_moderation()
    async def unlock_cmd(
        self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None, *, reason: str = ""
    ) -> None:
        """Unlock a text channel by resetting @everyone send_messages overwrite."""
        assert ctx.guild is not None
        target_ch = channel or (ctx.channel if isinstance(ctx.channel, discord.TextChannel) else None)
        if target_ch is None:
            await ctx.reply("Error: Please specify a valid text channel.", mention_author=False)
            return

        cleaned_reason = self._require_reason(reason)
        if cleaned_reason is None:
            await ctx.reply("Error: A reason is required. Usage: `!unlock [#channel] <reason>`", mention_author=False)
            return

        overwrite = target_ch.overwrites_for(ctx.guild.default_role)
        overwrite.send_messages = None
        try:
            await target_ch.set_permissions(
                ctx.guild.default_role,
                overwrite=overwrite,
                reason=f"{ctx.author}: {cleaned_reason}",
            )
        except (discord.Forbidden, discord.HTTPException) as exc:
            await ctx.reply(f"Error: Failed to unlock channel ({exc}).", mention_author=False)
            return

        await self._record_and_audit(
            ctx,
            action="Channel Unlock",
            target_name=f"#{target_ch.name}",
            target_id=target_ch.id,
            reason=cleaned_reason,
            color=discord.Color.green(),
        )
        await ctx.reply(f"Unlocked <#{target_ch.id}>.\nReason: {cleaned_reason}", mention_author=False)

    # --- Management Configuration Commands for Filter Words & Exemptions ---

    @commands.command(name="addword")
    @require_management()
    async def addword_cmd(self, ctx: commands.Context, *, word: str = "") -> None:
        """Add a prohibited word to the content filter (Founder / Co-Founder)."""
        assert ctx.guild is not None
        term = word.strip().lower()
        if not term:
            await ctx.reply("Usage: `!addword <word_or_phrase>`", mention_author=False)
            return
        added = await self.bot.db.add_prohibited_word(ctx.guild.id, term, ctx.author.id)  # type: ignore[attr-defined]
        msg = f"Added `{term}` to prohibited words." if added else f"`{term}` is already configured."
        await self._record_and_audit(
            ctx,
            action="Filter Word Added",
            target_name=f"Guild {ctx.guild.id}",
            target_id=ctx.guild.id,
            reason=f"Term: {term}",
            color=discord.Color.blurple(),
        )
        await ctx.reply(msg, mention_author=False)

    @commands.command(name="removeword")
    @require_management()
    async def removeword_cmd(self, ctx: commands.Context, *, word: str = "") -> None:
        """Remove a prohibited word from the content filter (Founder / Co-Founder)."""
        assert ctx.guild is not None
        term = word.strip().lower()
        if not term:
            await ctx.reply("Usage: `!removeword <word_or_phrase>`", mention_author=False)
            return
        removed = await self.bot.db.remove_prohibited_word(ctx.guild.id, term)  # type: ignore[attr-defined]
        msg = f"Removed `{term}`." if removed else f"`{term}` was not in the filter list."
        await ctx.reply(msg, mention_author=False)

    @commands.command(name="listwords")
    @require_moderation()
    async def listwords_cmd(self, ctx: commands.Context) -> None:
        """List configured prohibited words count/terms safely."""
        assert ctx.guild is not None
        words = await self.bot.db.list_prohibited_words(ctx.guild.id)  # type: ignore[attr-defined]
        if not words:
            await ctx.reply("No prohibited words are currently configured.", mention_author=False)
            return
        await ctx.reply(f"Configured prohibited words ({len(words)}): " + ", ".join(f"`{w}`" for w in words[:30]), mention_author=False)

    @commands.command(name="exempt")
    @require_management()
    async def exempt_cmd(self, ctx: commands.Context, scope: str, target_type: str, target_id: int) -> None:
        """Add an automod exemption: !exempt <antispam|antilink|content_filter> <channel|role|user> <id>."""
        assert ctx.guild is not None
        valid_scopes = {"antispam", "antilink", "content_filter"}
        valid_types = {"channel", "role", "user"}
        s = scope.lower().strip()
        t = target_type.lower().strip()
        if s not in valid_scopes or t not in valid_types:
            await ctx.reply(
                "Usage: `!exempt <antispam|antilink|content_filter> <channel|role|user> <id>`",
                mention_author=False,
            )
            return
        await self.bot.db.add_exemption(ctx.guild.id, t, target_id, s, ctx.author.id)  # type: ignore[attr-defined]
        await self._record_and_audit(
            ctx,
            action="Exemption Added",
            target_name=f"{t}:{target_id}",
            target_id=target_id,
            reason=f"Exempted from `{s}`",
            color=discord.Color.blurple(),
        )
        await ctx.reply(f"Added `{s}` exemption for `{t}` `{target_id}`.", mention_author=False)

    async def cog_command_error(self, ctx: commands.Context, error: commands.CommandError) -> None:
        """Log failed or unauthorized moderation commands to aud-bot and aud-sec."""
        audit = getattr(self.bot, "audit", None)
        cmd_name = ctx.command.qualified_name if ctx.command else "unknown"
        channel_disp = f"<#{ctx.channel.id}> (`{ctx.channel.id}`)"
        if audit is not None:
            await audit.bot_log.log_command_usage(
                command_name=cmd_name,
                user_name=str(ctx.author),
                user_id=ctx.author.id,
                channel_display=channel_disp,
                success=False,
                details=str(error),
            )
            if isinstance(error, commands.CheckFailure):
                await audit.sec.log_security_alert(
                    event_type="Unauthorized Moderation Attempt",
                    details=f"User attempted `!{cmd_name}` without required role permissions.",
                    member_name=str(ctx.author),
                    member_id=ctx.author.id,
                    channel_display=channel_disp,
                    severity_color=discord.Color.orange(),
                )

        if isinstance(error, commands.CheckFailure):
            await ctx.reply("Access denied: You do not have permission to run this moderation command.", mention_author=False)
        elif isinstance(error, commands.CommandOnCooldown):
            await ctx.reply(f"Cooldown active. Try again in {error.retry_after:.1f}s.", mention_author=False)
        elif isinstance(error, (commands.MemberNotFound, commands.ChannelNotFound, commands.BadArgument, commands.MissingRequiredArgument)):
            await ctx.reply(f"Invalid command arguments: {error}", mention_author=False)
        else:
            logger.exception("Unhandled error in moderation command %s: %s", cmd_name, error)
            await ctx.reply("An internal error occurred while executing that command.", mention_author=False)


async def setup(bot: commands.Bot) -> None:
    """Register ModerationCommandsCog."""
    await bot.add_cog(ModerationCommandsCog(bot))

