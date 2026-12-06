"""Security monitoring for suspicious join bursts and privileged role/permission updates."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Deque, Dict, Iterable, List, Optional

import discord


class SecurityMonitor:
    """Detects join raids/spikes and sensitive role/permission changes and logs to aud-sec."""

    def __init__(
        self,
        bot: discord.Client,
        *,
        join_burst_threshold: int = 5,
        join_burst_window_seconds: int = 15,
        new_account_hours: int = 24,
    ) -> None:
        self.bot = bot
        self.join_burst_threshold = join_burst_threshold
        self.join_burst_window_seconds = join_burst_window_seconds
        self.new_account_hours = new_account_hours
        self._join_history: Dict[int, Deque[float]] = defaultdict(deque)
        self._last_burst_alert: Dict[int, float] = {}

    def record_join_and_check_burst(self, guild_id: int, *, now: Optional[float] = None) -> int:
        """Track join timestamp and return current window count if burst threshold is met."""
        ts = now if now is not None else time.monotonic()
        queue = self._join_history[guild_id]
        while queue and ts - queue[0] > self.join_burst_window_seconds:
            queue.popleft()
        queue.append(ts)
        return len(queue)

    async def inspect_member_join(self, member: discord.Member, *, now: Optional[float] = None) -> bool:
        """Check for suspicious join bursts or newly created accounts joining. Returns True if alerted."""
        ts = now if now is not None else time.monotonic()
        burst_count = self.record_join_and_check_burst(member.guild.id, now=ts)
        audit = getattr(self.bot, "audit", None)
        alerted = False

        if burst_count >= self.join_burst_threshold:
            last_alert = self._last_burst_alert.get(member.guild.id, 0.0)
            if ts - last_alert >= self.join_burst_window_seconds:
                self._last_burst_alert[member.guild.id] = ts
                alerted = True
                if audit is not None:
                    await audit.sec.log_security_alert(
                        event_type="Suspicious Join Spike",
                        details=(
                            f"`{burst_count}` members joined within `{self.join_burst_window_seconds}s`.\n"
                            f"Latest join: {member.mention} (`{member.id}`)"
                        ),
                        member_name=str(member),
                        member_id=member.id,
                    )

        created_at = getattr(member, "created_at", None)
        if created_at is not None:
            cutoff = datetime.now(timezone.utc) - timedelta(hours=self.new_account_hours)
            if created_at > cutoff:
                alerted = True
                if audit is not None:
                    await audit.sec.log_security_alert(
                        event_type="New Account Joined",
                        details=(
                            f"Account created less than {self.new_account_hours}h ago "
                            f"(`{created_at.strftime('%Y-%m-%d %H:%M UTC')}`)."
                        ),
                        member_name=str(member),
                        member_id=member.id,
                        severity_color=discord.Color.orange(),
                    )
        return alerted

    async def inspect_role_update(
        self,
        member: discord.Member,
        added_roles: Iterable[discord.Role],
        removed_roles: Iterable[discord.Role],
    ) -> bool:
        """Alert aud-sec if privileged permissions or configured staff roles are modified."""
        cfg = getattr(self.bot, "config", None)
        staff_ids = set()
        if cfg is not None:
            for val in cfg.roles.as_dict().values():
                if val is not None:
                    staff_ids.add(val)

        sensitive_changes: List[str] = []
        for role in added_roles:
            perms = getattr(role, "permissions", None)
            is_priv = bool(
                perms
                and (
                    perms.administrator
                    or perms.manage_guild
                    or perms.manage_roles
                    or perms.ban_members
                    or perms.kick_members
                )
            )
            if role.id in staff_ids or is_priv:
                sensitive_changes.append(f"+ Added `{role.name}` (`{role.id}`)")

        for role in removed_roles:
            perms = getattr(role, "permissions", None)
            is_priv = bool(
                perms
                and (
                    perms.administrator
                    or perms.manage_guild
                    or perms.manage_roles
                    or perms.ban_members
                    or perms.kick_members
                )
            )
            if role.id in staff_ids or is_priv:
                sensitive_changes.append(f"- Removed `{role.name}` (`{role.id}`)")

        if not sensitive_changes:
            return False

        audit = getattr(self.bot, "audit", None)
        if audit is not None:
            await audit.sec.log_security_alert(
                event_type="Privileged Role Change",
                details="\n".join(sensitive_changes),
                member_name=str(member),
                member_id=member.id,
                severity_color=discord.Color.gold(),
            )
        return True

