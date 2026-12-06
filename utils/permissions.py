"""Centralized Role-ID-based authorization system.

Authorization strictly uses configured Role IDs from config.RoleConfig.
Role names alone never grant authority, and unconfigured (None) Role IDs never match.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Optional, Set

import discord
from discord.ext import commands

from config import RoleConfig


class PermissionAction(str, Enum):
    """Discrete authorization levels/capabilities across the bot."""

    OWNER_ONLY = "owner_only"
    SENSITIVE_CONFIG = "sensitive_config"
    MANAGEMENT = "management"
    SEND_MESSAGE_CMD = "send_message_cmd"
    MODERATION = "moderation"
    AUTOMOD_BYPASS = "automod_bypass"
    MEMBER = "member"


@dataclass(frozen=True)
class PermissionCheckResult:
    """Result of an authorization check with a reason for audit logging."""

    allowed: bool
    action: PermissionAction
    reason: str


def _configured_ids(*ids: Optional[int]) -> Set[int]:
    """Return only valid configured (non-None) role IDs."""
    return {role_id for role_id in ids if role_id is not None and role_id > 0}


def allowed_role_ids_for_action(action: PermissionAction, roles: RoleConfig) -> Set[int]:
    """Return the exact set of configured Role IDs permitted for a given action.

    Policy:
    - Founder: full control (including owner-only, sensitive config, management, !mess, mod, automod bypass)
    - Co-Founder: management privileges + !mess + moderation (NO owner-only, NO sensitive config, NO automod bypass)
    - MOD: moderation commands only (NO !mess, NO management, NO automod bypass)
    - Dev, Gamer, Div: Dev, Div: FFI, The Circle: no automatic elevated permissions
    """
    if action in (PermissionAction.OWNER_ONLY, PermissionAction.SENSITIVE_CONFIG, PermissionAction.AUTOMOD_BYPASS):
        return _configured_ids(roles.founder_id)

    if action in (PermissionAction.MANAGEMENT, PermissionAction.SEND_MESSAGE_CMD):
        return _configured_ids(roles.founder_id, roles.co_founder_id)

    if action == PermissionAction.MODERATION:
        return _configured_ids(roles.founder_id, roles.co_founder_id, roles.mod_id)

    return set()


def has_permission_for_roles(
    member_role_ids: Iterable[int],
    action: PermissionAction,
    roles: RoleConfig,
) -> PermissionCheckResult:
    """Evaluate whether a collection of member role IDs satisfies the required action."""
    if action == PermissionAction.MEMBER:
        return PermissionCheckResult(True, action, "Standard member action.")

    permitted_ids = allowed_role_ids_for_action(action, roles)
    if not permitted_ids:
        return PermissionCheckResult(
            False,
            action,
            f"No authorized role IDs are configured for '{action.value}'.",
        )

    member_set = set(member_role_ids)
    if member_set.intersection(permitted_ids):
        return PermissionCheckResult(True, action, "Authorized by configured role ID.")

    return PermissionCheckResult(
        False,
        action,
        f"Member lacks a configured role authorized for '{action.value}'.",
    )


def evaluate_member_permission(
    member: object,
    action: PermissionAction,
    roles: RoleConfig,
    guild_id_restriction: Optional[int] = None,
) -> PermissionCheckResult:
    """Evaluate permission for a Discord Member (or compatible mock object)."""
    if getattr(member, "bot", False):
        return PermissionCheckResult(False, action, "Bots are not permitted to invoke privileged actions.")

    guild = getattr(member, "guild", None)
    if guild is None:
        return PermissionCheckResult(False, action, "Command must be used inside a server.")

    if guild_id_restriction is not None and getattr(guild, "id", None) != guild_id_restriction:
        return PermissionCheckResult(False, action, "Action is restricted to the configured server.")

    member_roles = getattr(member, "roles", [])
    role_ids = [int(r.id) for r in member_roles if getattr(r, "id", None) is not None]
    return has_permission_for_roles(role_ids, action, roles)


def _make_role_check(action: PermissionAction):
    """Build a discord.ext.commands check predicate backed by bot.config.roles."""

    async def predicate(ctx: commands.Context) -> bool:
        if ctx.guild is None or not isinstance(ctx.author, discord.Member):
            raise commands.NoPrivateMessage("This command can only be used inside YOGESHH INDUSTRIES.")

        bot_cfg = getattr(ctx.bot, "config", None)
        if bot_cfg is None:
            raise commands.CheckFailure("Bot configuration is not loaded.")

        result = evaluate_member_permission(
            ctx.author,
            action,
            bot_cfg.roles,
            guild_id_restriction=bot_cfg.guild_id,
        )
        if not result.allowed:
            raise commands.CheckFailure(result.reason)
        return True

    return commands.check(predicate)


def require_founder():
    """Command check restricting execution strictly to configured Founder role ID."""
    return _make_role_check(PermissionAction.OWNER_ONLY)


def require_sensitive_config():
    """Command check restricting sensitive configuration to Founder role ID."""
    return _make_role_check(PermissionAction.SENSITIVE_CONFIG)


def require_management():
    """Command check allowing Founder or Co-Founder role IDs."""
    return _make_role_check(PermissionAction.MANAGEMENT)


def require_mess_permission():
    """Command check for !mess: Founder and Co-Founder only (MOD denied)."""
    return _make_role_check(PermissionAction.SEND_MESSAGE_CMD)


def require_moderation():
    """Command check for moderation commands: Founder, Co-Founder, and MOD."""
    return _make_role_check(PermissionAction.MODERATION)

