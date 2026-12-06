"""Audit logger for message deletions, edits, bulk purges, and automod message events (aud-mess)."""

from __future__ import annotations

from typing import Optional

import discord

from logging_system.base import AuditDispatcher, build_audit_embed


class MessageAuditLogger:
    """Logs message lifecycle and message moderation actions to aud-mess."""

    LOG_KEY = "aud-mess"

    def __init__(self, dispatcher: AuditDispatcher) -> None:
        self._dispatcher = dispatcher

    async def log_message_delete(self, message: discord.Message) -> bool:
        if message.guild is None:
            return False
        author = message.author
        content = self._dispatcher.sanitize(message.content or "*[No text content / attachment only]*")
        attachments = len(getattr(message, "attachments", []))
        detail = f"**Content:** {content}"
        if attachments:
            detail += f"\n**Attachments:** {attachments}"

        embed = build_audit_embed(
            event_type="Message Deleted",
            color=discord.Color.red(),
            member_name=str(author),
            member_id=author.id,
            channel_display=f"<#{message.channel.id}> (`{message.channel.id}`)",
            details=detail,
            extra_fields=[("Message ID", f"`{message.id}`", True)],
        )
        return await self._dispatcher.send_embed(
            self.LOG_KEY, embed, dedup_key=f"msg_del:{message.id}"
        )

    async def log_message_edit(self, before: discord.Message, after: discord.Message) -> bool:
        if after.guild is None:
            return False
        before_text = self._dispatcher.sanitize(before.content or "*[Empty]*")
        after_text = self._dispatcher.sanitize(after.content or "*[Empty]*")
        if before_text == after_text:
            return False

        embed = build_audit_embed(
            event_type="Message Edited",
            color=discord.Color.gold(),
            member_name=str(after.author),
            member_id=after.author.id,
            channel_display=f"<#{after.channel.id}> (`{after.channel.id}`)",
            details=f"**Before:** {before_text[:450]}\n**After:** {after_text[:450]}",
            extra_fields=[("Message ID", f"`{after.id}`", True)],
        )
        return await self._dispatcher.send_embed(
            self.LOG_KEY, embed, dedup_key=f"msg_edit:{after.id}:{after_text[:60]}"
        )

    async def log_bulk_delete(
        self,
        channel: discord.abc.GuildChannel,
        count: int,
        moderator: Optional[discord.Member] = None,
    ) -> bool:
        embed = build_audit_embed(
            event_type="Bulk Message Deletion",
            color=discord.Color.dark_orange(),
            channel_display=f"<#{channel.id}> (`{channel.id}`)",
            moderator_name=str(moderator) if moderator else None,
            moderator_id=moderator.id if moderator else None,
            details=f"`{count}` messages were bulk-deleted.",
        )
        return await self._dispatcher.send_embed(
            self.LOG_KEY, embed, dedup_key=f"bulk:{channel.id}:{count}"
        )

    async def log_message_moderation_action(
        self,
        member: discord.Member,
        channel: discord.abc.GuildChannel,
        rule_triggered: str,
        excerpt: str,
        message_id: Optional[int] = None,
    ) -> bool:
        safe_excerpt = self._dispatcher.sanitize(excerpt)
        embed = build_audit_embed(
            event_type="Message Moderation Action",
            color=discord.Color.dark_red(),
            member_name=str(member),
            member_id=member.id,
            channel_display=f"<#{channel.id}> (`{channel.id}`)",
            details=f"**Rule:** {rule_triggered}\n**Excerpt:** {safe_excerpt[:450]}",
        )
        dedup = f"msg_mod:{message_id or member.id}:{rule_triggered}"
        return await self._dispatcher.send_embed(self.LOG_KEY, embed, dedup_key=dedup)

