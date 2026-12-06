"""Unified automated moderation coordinator for incoming guild messages."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

import discord

from config import BotConfig
from database.db import DatabaseManager
from moderation.anti_link import AntiLinkDetector
from moderation.anti_spam import AntiSpamDetector
from moderation.content_filter import ContentFilter
from utils.permissions import PermissionAction, evaluate_member_permission

logger = logging.getLogger("yogeshh_bot.moderation.engine")


@dataclass(frozen=True)
class ModerationOutcome:
    """Summary of automated moderation inspection on a single message."""

    flagged: bool
    rule: Optional[str] = None
    reason: Optional[str] = None
    action_taken: Optional[str] = None


class ModerationEngine:
    """Coordinates anti-spam, anti-link, content filtering, exemptions, and progressive actions."""

    def __init__(
        self,
        bot: discord.Client,
        config: BotConfig,
        db: DatabaseManager,
    ) -> None:
        self.bot = bot
        self.config = config
        self.db = db
        self.anti_spam = AntiSpamDetector(
            max_messages=config.moderation.antispam_max_messages,
            window_seconds=config.moderation.antispam_window_seconds,
            repeat_threshold=config.moderation.antispam_repeat_threshold,
            cooldown_seconds=config.moderation.antispam_cooldown_seconds,
        )
        self.anti_link = AntiLinkDetector(
            block_invites=config.moderation.antilink_block_invites,
            allow_normal_urls=config.moderation.antilink_allow_normal_urls,
            exempt_channel_ids=config.moderation.exempt_link_channel_ids,
        )
        self.content_filter = ContentFilter()

    def _can_bypass(self, member: discord.Member) -> bool:
        """Only configured Founder role may bypass automated moderation."""
        return evaluate_member_permission(
            member,
            PermissionAction.AUTOMOD_BYPASS,
            self.config.roles,
            guild_id_restriction=self.config.guild_id,
        ).allowed

    async def _delete_safely(self, message: discord.Message) -> None:
        try:
            await message.delete()
        except (discord.NotFound, discord.Forbidden, discord.HTTPException) as exc:
            logger.debug("Could not delete flagged message %s: %s", message.id, exc)

    async def _apply_progressive_penalty(
        self,
        message: discord.Message,
        member: discord.Member,
        *,
        rule: str,
        reason: str,
        strike_count: int = 1,
    ) -> str:
        """Delete message, record warning in SQLite, apply progressive timeout if repeated, and log."""
        await self._delete_safely(message)

        bot_id = self.bot.user.id if self.bot.user else 0
        await self.db.add_warning(member.guild.id, member.id, bot_id, f"[{rule}] {reason}")
        total_warnings = await self.db.count_active_warnings(member.guild.id, member.id)

        action_desc = f"Message deleted + Warning issued (Active warnings: {total_warnings})"
        timeout_minutes = 0
        if strike_count >= 3 or total_warnings >= 5:
            timeout_minutes = 15
        elif strike_count == 2 or total_warnings >= 3:
            timeout_minutes = 5

        if timeout_minutes > 0 and hasattr(member, "timeout"):
            try:
                await member.timeout(
                    timedelta(minutes=timeout_minutes),
                    reason=f"AutoMod ({rule}): {reason}",
                )
                action_desc += f" + {timeout_minutes}m Timeout"
            except (discord.Forbidden, discord.HTTPException) as exc:
                logger.warning("AutoMod could not timeout %s: %s", member.id, exc)

        await self.db.record_mod_action(
            guild_id=member.guild.id,
            target_user_id=member.id,
            moderator_id=bot_id,
            action=f"automod_{rule.lower()}",
            reason=reason,
            details=action_desc,
        )

        audit = getattr(self.bot, "audit", None)
        if audit is not None:
            if isinstance(message.channel, discord.abc.GuildChannel):
                await audit.mess.log_message_moderation_action(
                    member=member,
                    channel=message.channel,
                    rule_triggered=rule,
                    excerpt=message.content or "[empty]",
                    message_id=message.id,
                )
            await audit.sec.log_moderation_action(
                action=f"AutoMod ({rule})",
                target_name=str(member),
                target_id=member.id,
                moderator_name=str(self.bot.user or "AutoMod"),
                moderator_id=bot_id,
                reason=reason,
                channel_display=f"<#{message.channel.id}> (`{message.channel.id}`)",
                extra_details=action_desc,
            )

        try:
            await message.channel.send(
                f"{member.mention}, your message was removed: **{reason}**.",
                delete_after=6.0,
                allowed_mentions=discord.AllowedMentions(users=True, everyone=False, roles=False),
            )
        except (discord.Forbidden, discord.HTTPException):
            pass

        return action_desc

    async def inspect_message(self, message: discord.Message) -> ModerationOutcome:
        """Run all enabled automated moderation checks on a guild message."""
        if message.guild is None or getattr(message.author, "bot", False):
            return ModerationOutcome(flagged=False)

        if self.config.guild_id is not None and message.guild.id != self.config.guild_id:
            return ModerationOutcome(flagged=False)

        if not isinstance(message.author, discord.Member):
            return ModerationOutcome(flagged=False)

        member = message.author
        if self._can_bypass(member):
            return ModerationOutcome(flagged=False)

        role_ids = [int(r.id) for r in getattr(member, "roles", []) if getattr(r, "id", None) is not None]
        channel_id = message.channel.id
        guild_id = message.guild.id

        # 1. Anti-Link (Invites & blocked domains)
        if not await self.db.is_exempt(
            guild_id, "antilink", channel_id=channel_id, user_id=member.id, role_ids=role_ids
        ):
            link_res = self.anti_link.check_message(message.content or "", channel_id=channel_id)
            if link_res.blocked:
                action = await self._apply_progressive_penalty(
                    message,
                    member,
                    rule="Anti-Link",
                    reason=link_res.reason or "Unauthorized link",
                )
                return ModerationOutcome(True, "Anti-Link", link_res.reason, action)

        # 2. Content Filter (Prohibited words)
        if not await self.db.is_exempt(
            guild_id, "content_filter", channel_id=channel_id, user_id=member.id, role_ids=role_ids
        ):
            words = await self.db.list_prohibited_words(guild_id)
            content_res = self.content_filter.check_message(message.content or "", words)
            if content_res.flagged:
                action = await self._apply_progressive_penalty(
                    message,
                    member,
                    rule="Content-Filter",
                    reason=content_res.reason or "Prohibited language",
                )
                return ModerationOutcome(True, "Content-Filter", content_res.reason, action)

        # 3. Anti-Spam (Flood & repeated messages)
        if not await self.db.is_exempt(
            guild_id, "antispam", channel_id=channel_id, user_id=member.id, role_ids=role_ids
        ):
            spam_res = self.anti_spam.check_message(guild_id, member.id, message.content or "")
            if spam_res.triggered:
                if spam_res.on_cooldown:
                    await self._delete_safely(message)
                    return ModerationOutcome(True, "Anti-Spam", spam_res.reason, "Deleted (cooldown)")
                action = await self._apply_progressive_penalty(
                    message,
                    member,
                    rule="Anti-Spam",
                    reason=spam_res.reason or "Spam detected",
                    strike_count=spam_res.strike_count,
                )
                return ModerationOutcome(True, "Anti-Spam", spam_res.reason, action)

        return ModerationOutcome(flagged=False)

