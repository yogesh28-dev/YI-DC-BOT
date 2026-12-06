"""Tests for Phase 4 (Welcome/Goodbye), Phase 5 (!mess), and Phase 6 (5-Channel SystemLogs)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
from discord.ext import commands
import pytest

from commands.messaging import MessagingCog
from config import BotConfig, RoleConfig, SystemLogChannels, TextChannels
from events.member_events import MemberEventsCog
from events.message_events import MessageEventsCog
from events.voice_events import VoiceEventsCog
from logging_system.base import AuditHub, sanitize_sensitive_text


def _make_role(role_id: int, name: str = "role") -> MagicMock:
    role = MagicMock(spec=discord.Role)
    role.id = role_id
    role.name = name
    role.permissions = discord.Permissions.none()
    return role


def _make_channel(channel_id: int, name: str, *, can_send: bool = True) -> MagicMock:
    ch = MagicMock(spec=discord.TextChannel)
    ch.id = channel_id
    ch.name = name
    ch.mention = f"<#{channel_id}>"
    ch.send = AsyncMock()
    perms = MagicMock()
    perms.view_channel = True
    perms.send_messages = can_send
    ch.permissions_for = MagicMock(return_value=perms)
    return ch


def _make_bot_with_channels(tmp_path: Path, roles: RoleConfig | None = None):
    cfg = BotConfig(
        discord_bot_token="secret-bot-token-xyz",
        database_path=tmp_path / "test.db",
        guild_id=500,
        roles=roles or RoleConfig(founder_id=1001, co_founder_id=1002, mod_id=1003, dev_id=1004),
    )

    channels = {
        TextChannels.WELCOME: _make_channel(TextChannels.WELCOME, "welcome"),
        TextChannels.BYEBYE: _make_channel(TextChannels.BYEBYE, "byebye"),
        TextChannels.ANNOUNCEMENT: _make_channel(TextChannels.ANNOUNCEMENT, "announcement"),
        TextChannels.SERVER_CHATS: _make_channel(TextChannels.SERVER_CHATS, "server-chats"),
        SystemLogChannels.AUD_MEM: _make_channel(SystemLogChannels.AUD_MEM, "aud-mem"),
        SystemLogChannels.AUD_MESS: _make_channel(SystemLogChannels.AUD_MESS, "aud-mess"),
        SystemLogChannels.AUD_VOICE: _make_channel(SystemLogChannels.AUD_VOICE, "aud-voice"),
        SystemLogChannels.AUD_SEC: _make_channel(SystemLogChannels.AUD_SEC, "aud-sec"),
        SystemLogChannels.AUD_BOT: _make_channel(SystemLogChannels.AUD_BOT, "aud-bot"),
    }

    bot = MagicMock()
    bot.config = cfg
    bot.user = SimpleNamespace(id=999, name="YogeshhBot")
    bot.can_run = AsyncMock(return_value=True)
    bot.get_channel = MagicMock(side_effect=lambda cid: channels.get(cid))
    bot.fetch_channel = AsyncMock(side_effect=lambda cid: channels.get(cid))
    bot.audit = AuditHub(bot, cfg)
    bot.security_monitor = None
    return bot, cfg, channels


def _make_member(
    user_id: int,
    name: str,
    role_ids: list[int],
    guild: MagicMock,
    *,
    nick: str | None = None,
) -> MagicMock:
    member = MagicMock(spec=discord.Member)
    member.id = user_id
    member.name = name
    member.display_name = nick or name
    member.nick = nick
    member.mention = f"<@{user_id}>"
    member.bot = False
    member.guild = guild
    member.roles = [_make_role(rid) for rid in role_ids]
    member.created_at = datetime(2024, 1, 1, tzinfo=timezone.utc)
    member.timed_out_until = None
    member.display_avatar = SimpleNamespace(url="https://example.com/avatar.png")
    member.__str__ = lambda self: f"{name}"
    return member


# ---------------------------------------------------------------------------
# Phase 4: Welcome & Goodbye Tests
# ---------------------------------------------------------------------------


async def test_welcome_and_goodbye_send_embeds_and_deduplicate(tmp_path: Path) -> None:
    bot, _, channels = _make_bot_with_channels(tmp_path)
    guild = MagicMock(spec=discord.Guild)
    guild.id = 500
    guild.name = "YOGESHH INDUSTRIES"
    guild.member_count = 42

    member = _make_member(12345, "NewUser", [], guild)
    cog = MemberEventsCog(bot)

    await cog.on_member_join(member)
    # Second identical join within TTL should be suppressed
    await cog.on_member_join(member)

    assert channels[TextChannels.WELCOME].send.await_count == 1
    sent_embed = channels[TextChannels.WELCOME].send.call_args.kwargs["embed"]
    assert "YOGESHH INDUSTRIES" in sent_embed.title
    assert "NewUser" in sent_embed.description
    assert channels[SystemLogChannels.AUD_MEM].send.await_count == 1

    await cog.on_member_remove(member)
    await cog.on_member_remove(member)  # duplicate suppressed
    assert channels[TextChannels.BYEBYE].send.await_count == 1
    assert channels[SystemLogChannels.AUD_MEM].send.await_count == 2


async def test_welcome_handles_missing_channel_gracefully(tmp_path: Path) -> None:
    bot, _, channels = _make_bot_with_channels(tmp_path)
    channels.pop(TextChannels.WELCOME)
    bot.fetch_channel = AsyncMock(side_effect=discord.NotFound(MagicMock(), "Missing"))

    guild = MagicMock(spec=discord.Guild)
    guild.id = 500
    guild.name = "YOGESHH INDUSTRIES"
    guild.member_count = 10
    member = _make_member(555, "GhostChannelUser", [], guild)

    cog = MemberEventsCog(bot)
    await cog.on_member_join(member)
    # Still logs join to aud-mem without raising
    assert channels[SystemLogChannels.AUD_MEM].send.await_count == 1


# ---------------------------------------------------------------------------
# Phase 5: !mess Command Tests
# ---------------------------------------------------------------------------


def _make_ctx(bot, author, channel, guild):
    ctx = MagicMock(spec=commands.Context)
    ctx.bot = bot
    ctx.author = author
    ctx.channel = channel
    ctx.guild = guild
    ctx.reply = AsyncMock()
    return ctx


async def test_mess_defaults_to_announcement_and_supports_channel_override(tmp_path: Path) -> None:
    bot, _, channels = _make_bot_with_channels(tmp_path)
    guild = MagicMock(spec=discord.Guild)
    guild.id = 500
    guild.me = _make_member(999, "Bot", [], guild)
    guild.text_channels = list(channels.values())
    guild.get_channel = MagicMock(side_effect=lambda cid: channels.get(cid))

    founder = _make_member(1, "FounderUser", [1001], guild)
    co_founder = _make_member(2, "CoFounderUser", [1002], guild)
    cog = MessagingCog(bot)

    # Default ANNOUNCEMENT channel
    ctx1 = _make_ctx(bot, founder, channels[TextChannels.SERVER_CHATS], guild)
    await cog.mess_command.callback(cog, ctx1, content="Hello everyone")
    channels[TextChannels.ANNOUNCEMENT].send.assert_awaited_once()
    assert channels[TextChannels.ANNOUNCEMENT].send.call_args.args[0] == "Hello everyone"

    # Explicit channel by #NAME
    ctx2 = _make_ctx(bot, co_founder, channels[TextChannels.ANNOUNCEMENT], guild)
    await cog.mess_command.callback(cog, ctx2, content="#SERVER-CHATS Team update!")
    channels[TextChannels.SERVER_CHATS].send.assert_awaited_once()
    assert channels[TextChannels.SERVER_CHATS].send.call_args.args[0] == "Team update!"
    assert channels[SystemLogChannels.AUD_BOT].send.await_count == 2


async def test_mess_blocks_mass_mentions_and_invalid_channel(tmp_path: Path) -> None:
    bot, _, channels = _make_bot_with_channels(tmp_path)
    guild = MagicMock(spec=discord.Guild)
    guild.id = 500
    guild.me = _make_member(999, "Bot", [], guild)
    guild.text_channels = list(channels.values())
    guild.get_channel = MagicMock(side_effect=lambda cid: channels.get(cid))

    founder = _make_member(1, "FounderUser", [1001], guild)
    cog = MessagingCog(bot)

    ctx1 = _make_ctx(bot, founder, channels[TextChannels.SERVER_CHATS], guild)
    await cog.mess_command.callback(cog, ctx1, content="Ping @everyone right now")
    channels[TextChannels.ANNOUNCEMENT].send.assert_not_awaited()
    assert "mass mentions" in ctx1.reply.call_args.args[0].lower()

    ctx2 = _make_ctx(bot, founder, channels[TextChannels.SERVER_CHATS], guild)
    await cog.mess_command.callback(cog, ctx2, content="#nonexistent-channel Hello")
    channels[TextChannels.ANNOUNCEMENT].send.assert_not_awaited()
    assert "invalid" in ctx2.reply.call_args.args[0].lower()
    assert channels[SystemLogChannels.AUD_BOT].send.await_count == 2


async def test_mess_denies_mod_and_ordinary_member_via_check_and_logs_to_aud_bot(tmp_path: Path) -> None:
    bot, _, channels = _make_bot_with_channels(tmp_path)
    guild = MagicMock(spec=discord.Guild)
    guild.id = 500

    mod_member = _make_member(3, "ModUser", [1003], guild)
    regular_member = _make_member(4, "RegularUser", [1004], guild)
    cog = MessagingCog(bot)

    for unauthorized in (mod_member, regular_member):
        ctx = _make_ctx(bot, unauthorized, channels[TextChannels.SERVER_CHATS], guild)
        ctx.command = cog.mess_command
        with pytest.raises(commands.CheckFailure):
            await cog.mess_command.can_run(ctx)
        await cog.mess_command_error(ctx, commands.CheckFailure("Unauthorized"))
        assert "Access denied" in ctx.reply.call_args.args[0]

    assert channels[SystemLogChannels.AUD_BOT].send.await_count == 2


# ---------------------------------------------------------------------------
# Phase 6: 5-Channel Logging, Sanitization, Extensibility, Message/Voice Listeners
# ---------------------------------------------------------------------------


async def test_audit_hub_channels_extensibility_and_secret_redaction(tmp_path: Path) -> None:
    bot, cfg, channels = _make_bot_with_channels(tmp_path)
    hub = bot.audit

    assert set(hub.dispatcher.registry.keys()) == {"aud-mem", "aud-mess", "aud-voice", "aud-sec", "aud-bot"}
    # Extensible registration for future 6th channel
    custom_ch = _make_channel(7777777, "aud-future")
    channels[7777777] = custom_ch
    hub.dispatcher.register_channel("aud-future", 7777777)
    assert hub.dispatcher.registry["aud-future"] == 7777777

    # Secret sanitization
    raw = f"Error with token={cfg.discord_bot_token} and AIzaSyDummyKeyValue123456789012345"
    cleaned = sanitize_sensitive_text(raw, secrets=(cfg.discord_bot_token,))
    assert cfg.discord_bot_token not in cleaned
    assert "AIzaSy" not in cleaned
    assert "[REDACTED]" in cleaned

    # Duplicate log suppression
    await hub.bot_log.log_internal_error(context="unit", error_summary="sample error")
    await hub.bot_log.log_internal_error(context="unit", error_summary="sample error")
    assert channels[SystemLogChannels.AUD_BOT].send.await_count == 1


async def test_message_and_voice_event_routing(tmp_path: Path) -> None:
    bot, _, channels = _make_bot_with_channels(tmp_path)
    guild = MagicMock(spec=discord.Guild)
    guild.id = 500
    member = _make_member(10, "VoiceAndMsgUser", [], guild)

    msg_cog = MessageEventsCog(bot)
    msg = MagicMock(spec=discord.Message)
    msg.id = 888
    msg.guild = guild
    msg.author = member
    msg.channel = channels[TextChannels.SERVER_CHATS]
    msg.content = "Deleted test text"
    msg.attachments = []
    await msg_cog.on_message_delete(msg)
    assert channels[SystemLogChannels.AUD_MESS].send.await_count == 1

    # Deletions inside SystemLogs channels must be ignored
    log_msg = MagicMock(spec=discord.Message)
    log_msg.id = 889
    log_msg.guild = guild
    log_msg.author = member
    log_msg.channel = channels[SystemLogChannels.AUD_MESS]
    log_msg.content = "ignore me"
    await msg_cog.on_message_delete(log_msg)
    assert channels[SystemLogChannels.AUD_MESS].send.await_count == 1

    # Voice events
    voice_cog = VoiceEventsCog(bot)
    vc1 = MagicMock(spec=discord.VoiceChannel)
    vc1.id = 201
    vc1.name = "The Plug"
    vc2 = MagicMock(spec=discord.VoiceChannel)
    vc2.id = 202
    vc2.name = "Slide In"

    s_none = SimpleNamespace(channel=None, mute=False, deaf=False)
    s_vc1 = SimpleNamespace(channel=vc1, mute=False, deaf=False)
    s_vc2_muted = SimpleNamespace(channel=vc2, mute=True, deaf=False)

    await voice_cog.on_voice_state_update(member, s_none, s_vc1)
    await voice_cog.on_voice_state_update(member, s_vc1, s_vc2_muted)
    # 1 join + 1 switch + 1 server mute change = 3 embeds in aud-voice
    assert channels[SystemLogChannels.AUD_VOICE].send.await_count == 3
