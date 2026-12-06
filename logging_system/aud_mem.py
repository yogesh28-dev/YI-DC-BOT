"""Audit logger for member lifecycle and profile updates (aud-mem)."""

from __future__ import annotations

from typing import Iterable, Optional

import discord

from logging_system.base import AuditDispatcher, build_audit_embed


class MemberAuditLogger:
    """Logs member join, leave, nickname, role, and profile updates to aud-mem."""

    LOG_KEY = "aud-mem"

    def __init__(self, dispatcher: AuditDispatcher) -> None:
        self._dispatcher = dispatcher

    async def log_member_join(self, member: discord.Member) -> bool:
        created = member.created_at.strftime("%Y-%m-%d %H:%M UTC") if member.created_at else "Unknown"
        embed = build_audit_embed(
            event_type="Member Joined",
            color=discord.Color.green(),
            member_name=str(member),
            member_id=member.id,
            channel_display=f"{member.guild.name} (Total: {member.guild.member_count})",
            details=f"Account created: `{created}`",
        )
        return await self._dispatcher.send_embed(
            self.LOG_KEY, embed, dedup_key=f"join:{member.guild.id}:{member.id}"
        )

    async def log_member_leave(self, member: discord.Member) -> bool:
        role_mentions = [r.name for r in getattr(member, "roles", []) if getattr(r, "name", "") != "@everyone"]
        roles_str = ", ".join(role_mentions) if role_mentions else "None"
        embed = build_audit_embed(
            event_type="Member Left",
            color=discord.Color.orange(),
            member_name=str(member),
            member_id=member.id,
            channel_display=f"{member.guild.name} (Total: {member.guild.member_count})",
            details=f"Roles at departure: {roles_str}",
        )
        return await self._dispatcher.send_embed(
            self.LOG_KEY, embed, dedup_key=f"leave:{member.guild.id}:{member.id}"
        )

    async def log_nickname_change(
        self,
        member: discord.Member,
        before_nick: Optional[str],
        after_nick: Optional[str],
    ) -> bool:
        embed = build_audit_embed(
            event_type="Nickname Changed",
            color=discord.Color.blurple(),
            member_name=str(member),
            member_id=member.id,
            details=f"Before: `{before_nick or member.name}`\nAfter: `{after_nick or member.name}`",
        )
        return await self._dispatcher.send_embed(
            self.LOG_KEY,
            embed,
            dedup_key=f"nick:{member.id}:{before_nick}->{after_nick}",
        )

    async def log_role_changes(
        self,
        member: discord.Member,
        added_roles: Iterable[discord.Role],
        removed_roles: Iterable[discord.Role],
    ) -> bool:
        added_list = [f"{r.name} (`{r.id}`)" for r in added_roles]
        removed_list = [f"{r.name} (`{r.id}`)" for r in removed_roles]
        if not added_list and not removed_list:
            return False

        parts = []
        if added_list:
            parts.append("**Added:** " + ", ".join(added_list))
        if removed_list:
            parts.append("**Removed:** " + ", ".join(removed_list))

        event_title = "Roles Added" if added_list and not removed_list else (
            "Roles Removed" if removed_list and not added_list else "Member Roles Updated"
        )
        embed = build_audit_embed(
            event_type=event_title,
            color=discord.Color.blue(),
            member_name=str(member),
            member_id=member.id,
            details="\n".join(parts),
        )
        sig = f"roles:{member.id}:{','.join(added_list)}:{','.join(removed_list)}"
        return await self._dispatcher.send_embed(self.LOG_KEY, embed, dedup_key=sig)

    async def log_member_update(self, member: discord.Member, summary: str) -> bool:
        embed = build_audit_embed(
            event_type="Member Profile Updated",
            color=discord.Color.teal(),
            member_name=str(member),
            member_id=member.id,
            details=self._dispatcher.sanitize(summary),
        )
        return await self._dispatcher.send_embed(
            self.LOG_KEY, embed, dedup_key=f"update:{member.id}:{summary}"
        )

