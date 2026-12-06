"""Tests for Phase 7 (Moderation Engine & Commands) and Phase 8 (Modular AI System)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
from discord.ext import commands
import pytest

from ai.context import build_fallback_response
from ai.provider import AIProviderError, BaseAIProvider, GeminiProvider, OpenAIProvider, create_ai_provider
from ai.responder import AIResponder
from commands.moderation_cmds import ModerationCommandsCog, parse_duration
from config import AIConfig, BotConfig, RoleConfig, SystemLogChannels, TextChannels
from database.db import DatabaseManager
from logging_system.base import AuditHub
from moderation.anti_link import AntiLinkDetector
from moderation.anti_spam import AntiSpamDetector
from moderation.content_filter import ContentFilter
from moderation.engine import ModerationEngine
from moderation.security_monitor import SecurityMonitor


def _make_role(role_id: int, position: int = 1, *, admin: bool = False) -> MagicMock:
    role = MagicMock(spec=discord.Role)
    role.id = role_id
    role.name = f"role-{role_id}"
    role.position = position
    perms = discord.Permissions.none()
    perms.administrator = admin
    role.permissions = perms
    role.__ge__ = lambda self, other: self.position >= other.position
    role.__gt__ = lambda self, other: self.position > other.position
    role.__le__ = lambda self, other: self.position <= other.position
    role.__lt__ = lambda self, other: self.position < other.position
    return role


def _make_channel(channel_id: int, name: str) -> MagicMock:
    ch = MagicMock(spec=discord.TextChannel)
    ch.id = channel_id
    ch.name = name
    ch.mention = f"<#{channel_id}>"
    ch.send = AsyncMock()
    ch.purge = AsyncMock(return_value=[MagicMock(), MagicMock(), MagicMock()])
    overwrite = discord.PermissionOverwrite()
    ch.overwrites_for = MagicMock(return_value=overwrite)
    ch.set_permissions = AsyncMock()
    return ch


def _make_member(
    user_id: int,
    name: str,
    role_ids: list[int],
    guild: MagicMock,
    *,
    top_pos: int = 1,
) -> MagicMock:
    member = MagicMock(spec=discord.Member)
    member.id = user_id
    member.name = name
    member.display_name = name
    member.mention = f"<@{user_id}>"
    member.bot = False
    member.guild = guild
    roles = [_make_role(rid, position=top_pos) for rid in role_ids]
    member.roles = roles
    member.top_role = roles[-1] if roles else _make_role(0, position=0)
    member.created_at = datetime(2023, 5, 1, tzinfo=timezone.utc)
    member.timeout = AsyncMock()
    member.kick = AsyncMock()
    member.ban = AsyncMock()
    member.__str__ = lambda self: name
    return member


# ---------------------------------------------------------------------------
# Phase 7: AutoMod Unit Tests
# ---------------------------------------------------------------------------


def test_anti_spam_flood_repeat_and_cooldown() -> None:
    detector = AntiSpamDetector(max_messages=3, window_seconds=5, repeat_threshold=3, cooldown_seconds=10)

    # 3 distinct messages allowed
    for i in range(3):
        assert detector.check_message(1, 10, f"hello {i}", now=100.0 + i * 0.5).triggered is False

    # 4th message triggers flood
    res = detector.check_message(1, 10, "fourth", now=102.0)
    assert res.triggered is True
    assert res.strike_count == 1
    assert res.on_cooldown is False

    # Immediate next message is on cooldown
    res_cd = detector.check_message(1, 10, "fifth", now=103.0)
    assert res_cd.triggered is True
    assert res_cd.on_cooldown is True

    # After cooldown expires, repeat message check works for another user
    assert detector.check_message(1, 20, "copy me", now=200.0).triggered is False
    assert detector.check_message(1, 20, "copy me", now=201.0).triggered is False
    rep = detector.check_message(1, 20, "copy me", now=202.0)
    assert rep.triggered is True
    assert "Repeated" in (rep.reason or "")


def test_anti_link_invites_urls_and_links_channel_exemption() -> None:
    detector = AntiLinkDetector(
        block_invites=True,
        allow_normal_urls=True,
        exempt_channel_ids=frozenset({TextChannels.LINKS}),
    )

    # Normal URLs allowed in general chat
    assert detector.check_message("Check https://github.com/python", channel_id=TextChannels.SERVER_CHATS).blocked is False
    # Discord invites blocked in general chat
    inv = detector.check_message("Join discord.gg/abc123 now", channel_id=TextChannels.SERVER_CHATS)
    assert inv.blocked is True
    # Invites/links allowed in LINKS channel
    assert detector.check_message("Join discord.gg/abc123", channel_id=TextChannels.LINKS).blocked is False


def test_content_filter_word_boundary_prevents_false_positives() -> None:
    flt = ContentFilter()
    words = ["badword", "scam"]

    assert flt.check_message("This is a badge of honor", words).flagged is False
    assert flt.check_message("This is scampish", words).flagged is False
    res = flt.check_message("Do not post BADWORD here!", words)
    assert res.flagged is True
    assert res.matched_word == "badword"


async def test_moderation_engine_founder_bypass_and_progressive_actions(tmp_path: Path) -> None:
    cfg = BotConfig(
        discord_bot_token="token",
        database_path=tmp_path / "mod_engine.db",
        guild_id=500,
        roles=RoleConfig(founder_id=1001, co_founder_id=1002, mod_id=1003),
    )
    db = DatabaseManager(cfg.database_path)
    await db.initialize()

    channels = {
        TextChannels.SERVER_CHATS: _make_channel(TextChannels.SERVER_CHATS, "server-chats"),
        SystemLogChannels.AUD_MESS: _make_channel(SystemLogChannels.AUD_MESS, "aud-mess"),
        SystemLogChannels.AUD_SEC: _make_channel(SystemLogChannels.AUD_SEC, "aud-sec"),
    }
    bot = MagicMock()
    bot.config = cfg
    bot.user = SimpleNamespace(id=999, name="Bot")
    bot.get_channel = MagicMock(side_effect=lambda cid: channels.get(cid))
    bot.fetch_channel = AsyncMock(side_effect=lambda cid: channels.get(cid))
    bot.audit = AuditHub(bot, cfg)

    guild = MagicMock(spec=discord.Guild)
    guild.id = 500
    founder = _make_member(1, "Founder", [1001], guild, top_pos=10)
    co_founder = _make_member(2, "CoFounder", [1002], guild, top_pos=8)
    user = _make_member(3, "Member", [], guild, top_pos=1)

    engine = ModerationEngine(bot, cfg, db)

    try:
        # Founder bypasses invite filter
        f_msg = MagicMock(spec=discord.Message)
        f_msg.id = 11
        f_msg.guild = guild
        f_msg.author = founder
        f_msg.channel = channels[TextChannels.SERVER_CHATS]
        f_msg.content = "discord.gg/official"
        f_msg.delete = AsyncMock()
        assert (await engine.inspect_message(f_msg)).flagged is False
        f_msg.delete.assert_not_awaited()

        # Co-Founder is NOT automatically exempt (rule #5)
        cf_msg = MagicMock(spec=discord.Message)
        cf_msg.id = 12
        cf_msg.guild = guild
        cf_msg.author = co_founder
        cf_msg.channel = channels[TextChannels.SERVER_CHATS]
        cf_msg.content = "discord.gg/random"
        cf_msg.delete = AsyncMock()
        cf_out = await engine.inspect_message(cf_msg)
        assert cf_out.flagged is True
        cf_msg.delete.assert_awaited_once()

        # Regular member triggers 3 warnings -> 3rd triggers 5m timeout
        await db.add_prohibited_word(500, "forbidden", added_by=1)
        for idx in range(3):
            u_msg = MagicMock(spec=discord.Message)
            u_msg.id = 20 + idx
            u_msg.guild = guild
            u_msg.author = user
            u_msg.channel = channels[TextChannels.SERVER_CHATS]
            u_msg.content = "forbidden"
            u_msg.delete = AsyncMock()
            await engine.inspect_message(u_msg)

        assert await db.count_active_warnings(500, user.id) == 3
        assert user.timeout.await_count >= 1
        user.ban.assert_not_awaited()  # Never auto-bans
    finally:
        await db.close()


async def test_security_monitor_join_burst_and_privileged_role(tmp_path: Path) -> None:
    cfg = BotConfig(discord_bot_token="token", database_path=tmp_path / "sec.db", roles=RoleConfig(mod_id=1003))
    aud_sec = _make_channel(SystemLogChannels.AUD_SEC, "aud-sec")
    bot = MagicMock()
    bot.config = cfg
    bot.get_channel = MagicMock(return_value=aud_sec)
    bot.audit = AuditHub(bot, cfg)

    guild = MagicMock(spec=discord.Guild)
    guild.id = 500
    monitor = SecurityMonitor(bot, join_burst_threshold=3, join_burst_window_seconds=15)

    for i in range(3):
        m = _make_member(50 + i, f"Joiner{i}", [], guild)
        await monitor.inspect_member_join(m, now=1000.0 + i)

    assert aud_sec.send.await_count == 1
    assert "Join Spike" in aud_sec.send.call_args.kwargs["embed"].title

    admin_role = _make_role(888, position=5, admin=True)
    m_role = _make_member(70, "Promoted", [], guild)
    await monitor.inspect_role_update(m_role, [admin_role], [])
    assert aud_sec.send.await_count == 2


# ---------------------------------------------------------------------------
# Phase 7: Moderation Commands Tests
# ---------------------------------------------------------------------------


async def test_moderation_commands_hierarchy_persistence_and_audits(tmp_path: Path) -> None:
    cfg = BotConfig(
        discord_bot_token="token",
        database_path=tmp_path / "cmds.db",
        guild_id=500,
        roles=RoleConfig(founder_id=1001, co_founder_id=1002, mod_id=1003, dev_id=1004),
    )
    db = DatabaseManager(cfg.database_path)
    await db.initialize()

    channels = {
        TextChannels.SERVER_CHATS: _make_channel(TextChannels.SERVER_CHATS, "server-chats"),
        SystemLogChannels.AUD_MESS: _make_channel(SystemLogChannels.AUD_MESS, "aud-mess"),
        SystemLogChannels.AUD_SEC: _make_channel(SystemLogChannels.AUD_SEC, "aud-sec"),
        SystemLogChannels.AUD_BOT: _make_channel(SystemLogChannels.AUD_BOT, "aud-bot"),
    }
    bot = MagicMock()
    bot.config = cfg
    bot.db = db
    bot.user = SimpleNamespace(id=999, name="Bot")
    bot.can_run = AsyncMock(return_value=True)
    bot.get_channel = MagicMock(side_effect=lambda cid: channels.get(cid))
    bot.audit = AuditHub(bot, cfg)

    guild = MagicMock(spec=discord.Guild)
    guild.id = 500
    guild.owner_id = 9999
    guild.default_role = _make_role(500, position=0)
    guild.me = _make_member(999, "Bot", [2000], guild, top_pos=20)

    mod = _make_member(10, "ModUser", [1003], guild, top_pos=10)
    founder = _make_member(1, "Founder", [1001], guild, top_pos=15)
    target = _make_member(20, "TargetMember", [1004], guild, top_pos=2)

    cog = ModerationCommandsCog(bot)

    def make_ctx(actor):
        ctx = MagicMock(spec=commands.Context)
        ctx.bot = bot
        ctx.author = actor
        ctx.guild = guild
        ctx.channel = channels[TextChannels.SERVER_CHATS]
        ctx.reply = AsyncMock()
        ctx.send = AsyncMock()
        ctx.command = SimpleNamespace(qualified_name="warn")
        return ctx

    try:
        # Duration parser checks
        assert parse_duration("10m") == timedelta(minutes=10)
        assert parse_duration("2h") == timedelta(hours=2)
        assert parse_duration("0m") is None
        assert parse_duration("abc") is None

        # !warn requires reason
        ctx_mod = make_ctx(mod)
        await cog.warn_cmd.callback(cog, ctx_mod, target, reason="")
        assert "reason is required" in ctx_mod.reply.call_args.args[0].lower()

        # !warn succeeds & persists
        await cog.warn_cmd.callback(cog, ctx_mod, target, reason="Spamming chat")
        assert await db.count_active_warnings(500, target.id) == 1

        # !warnings displays history
        await cog.warnings_cmd.callback(cog, ctx_mod, target)
        assert "Active Warnings" in ctx_mod.reply.call_args.kwargs["embed"].title

        # Hierarchy check: MOD cannot kick Founder
        await cog.kick_cmd.callback(cog, ctx_mod, founder, reason="test")
        founder.kick.assert_not_awaited()
        assert "founder" in ctx_mod.reply.call_args.args[0].lower() or "hierarchy" in ctx_mod.reply.call_args.args[0].lower()

        # !timeout, !untimeout, !kick, !ban, !purge, !lock, !unlock
        await cog.timeout_cmd.callback(cog, ctx_mod, target, "10m", reason="Cooling off")
        target.timeout.assert_awaited()
        await cog.untimeout_cmd.callback(cog, ctx_mod, target, reason="Appealed")
        await cog.kick_cmd.callback(cog, ctx_mod, target, reason="Rule violation")
        target.kick.assert_awaited_once()
        await cog.ban_cmd.callback(cog, ctx_mod, target, reason="Severe abuse")
        target.ban.assert_awaited_once()
        await cog.purge_cmd.callback(cog, ctx_mod, 2, reason="Cleanup")
        channels[TextChannels.SERVER_CHATS].purge.assert_awaited_once()
        await cog.lock_cmd.callback(cog, ctx_mod, channels[TextChannels.SERVER_CHATS], reason="Raid lock")
        await cog.unlock_cmd.callback(cog, ctx_mod, channels[TextChannels.SERVER_CHATS], reason="All clear")
        assert channels[TextChannels.SERVER_CHATS].set_permissions.await_count == 2

        # Unauthorized member blocked + logged in aud-bot & aud-sec
        ctx_unauth = make_ctx(target)
        with pytest.raises(commands.CheckFailure):
            await cog.warn_cmd.can_run(ctx_unauth)
        await cog.cog_command_error(ctx_unauth, commands.CheckFailure("Unauthorized"))
        assert channels[SystemLogChannels.AUD_BOT].send.await_count >= 1
        assert channels[SystemLogChannels.AUD_SEC].send.await_count >= 6
    finally:
        await db.close()


# ---------------------------------------------------------------------------
# Phase 8: Modular AI Interaction Tests
# ---------------------------------------------------------------------------


class _FakeSuccessProvider(BaseAIProvider):
    provider_name = "fake-gemini"

    def __init__(self) -> None:
        self.calls = 0

    async def generate_reply(self, *, system_prompt: str, messages: list[dict[str, str]]) -> str:
        self.calls += 1
        assert "YOGESHH INDUSTRIES" in system_prompt
        return f"Hello! I received {len(messages)} context turn(s). @everyone check rules."


class _FakeFailingProvider(BaseAIProvider):
    provider_name = "gemini"

    async def generate_reply(self, *, system_prompt: str, messages: list[dict[str, str]]) -> str:
        raise AIProviderError("Gemini API rate/quota limit reached.", is_rate_limit=True)


def test_ai_provider_factory_and_fallback() -> None:
    gem = create_ai_provider(AIConfig(provider="gemini", api_key=None))
    assert isinstance(gem, GeminiProvider)
    oai = create_ai_provider(AIConfig(provider="openai", api_key=None))
    assert isinstance(oai, OpenAIProvider)

    cfg = BotConfig()
    assert cfg.ai.community_messages_enabled is False
    assert "RULES" in build_fallback_response("What are the rules?", cfg) or str(cfg.text_channels.RULES) in build_fallback_response("What are the rules?", cfg)


async def test_ai_responder_channels_mentions_cooldown_and_error_fallback(tmp_path: Path) -> None:
    cfg = BotConfig(
        discord_bot_token="token",
        database_path=tmp_path / "ai.db",
        guild_id=500,
    )
    aud_bot = _make_channel(SystemLogChannels.AUD_BOT, "aud-bot")
    bot = MagicMock()
    bot.config = cfg
    bot.user = SimpleNamespace(id=999, name="YogeshhBot")
    bot.get_channel = MagicMock(return_value=aud_bot)
    bot.audit = AuditHub(bot, cfg)

    guild = MagicMock(spec=discord.Guild)
    guild.id = 500
    member = _make_member(42, "Curiosity", [], guild)

    provider = _FakeSuccessProvider()
    responder = AIResponder(bot, cfg, provider=provider)

    # 1. Responds in SERVER-CHATS and sanitizes @everyone
    m1 = MagicMock(spec=discord.Message)
    m1.guild = guild
    m1.author = member
    m1.channel = _make_channel(TextChannels.SERVER_CHATS, "server-chats")
    m1.content = "Tell me about YOGESHH INDUSTRIES"
    m1.mentions = []
    m1.reply = AsyncMock()

    assert await responder.handle_message(m1, now=100.0) is True
    assert provider.calls == 1
    sent_text = m1.reply.call_args.args[0]
    assert "@everyone" not in sent_text
    assert "@\u200beveryone" in sent_text

    # 2. Enforces per-user cooldown
    assert await responder.handle_message(m1, now=101.0) is False
    assert provider.calls == 1

    # 3. Ignores prefix commands even in SERVER-CHATS
    cmd_msg = MagicMock(spec=discord.Message)
    cmd_msg.guild = guild
    cmd_msg.author = member
    cmd_msg.channel = m1.channel
    cmd_msg.content = "!mess hello"
    cmd_msg.mentions = []
    cmd_msg.reply = AsyncMock()
    assert await responder.handle_message(cmd_msg, now=200.0) is False

    # 4. Responds when mentioned in another channel
    other_ch = _make_channel(TextChannels.DEV_CHATS, "dev-chats")
    m_mention = MagicMock(spec=discord.Message)
    m_mention.guild = guild
    m_mention.author = member
    m_mention.channel = other_ch
    m_mention.content = "<@999> where are the rules?"
    m_mention.mentions = [bot.user]
    m_mention.reply = AsyncMock()
    assert await responder.handle_message(m_mention, now=300.0) is True

    # 5. Graceful fallback + aud-bot logging when Gemini API fails
    failing_responder = AIResponder(bot, cfg, provider=_FakeFailingProvider())
    m_fail = MagicMock(spec=discord.Message)
    m_fail.guild = guild
    m_fail.author = member
    m_fail.channel = m1.channel
    m_fail.content = "What are the server rules?"
    m_fail.mentions = []
    m_fail.reply = AsyncMock()
    assert await failing_responder.handle_message(m_fail, now=400.0) is True
    assert str(cfg.text_channels.RULES) in m_fail.reply.call_args.args[0]
    assert aud_bot.send.await_count == 1


async def test_unban_command_and_on_message_orchestration_and_word_persistence(tmp_path: Path) -> None:
    from main import YogeshhBot

    db_path = tmp_path / "orchestration.db"
    cfg = BotConfig(
        discord_bot_token="token",
        database_path=db_path,
        guild_id=500,
        roles=RoleConfig(founder_id=1001, co_founder_id=1002, mod_id=1003),
    )
    bot = YogeshhBot(cfg)
    await bot.setup_hook()
    try:
        # Persist prohibited word and verify restart survival
        assert await bot.db.add_prohibited_word(500, "badlinkword", added_by=1) is True
        assert await bot.db.list_prohibited_words(500) == ["badlinkword"]

        # Verify !unban works with guild.bans async iterator
        guild = MagicMock(spec=discord.Guild)
        guild.id = 500
        banned_user = SimpleNamespace(id=777, name="BannedPerson", __str__=lambda self: "BannedPerson")

        async def _fake_bans():
            yield SimpleNamespace(user=banned_user, reason="Old ban")

        guild.bans = _fake_bans
        guild.unban = AsyncMock()
        mod = _make_member(10, "ModUser", [1003], guild, top_pos=10)
        ch = _make_channel(TextChannels.SERVER_CHATS, "server-chats")
        ctx = MagicMock(spec=commands.Context)
        ctx.bot = bot
        ctx.author = mod
        ctx.guild = guild
        ctx.channel = ch
        ctx.reply = AsyncMock()
        ctx.send = AsyncMock()

        mod_cog = bot.get_cog("ModerationCommandsCog")
        assert mod_cog is not None
        await mod_cog.unban_cmd.callback(mod_cog, ctx, "777", reason="Appeal approved")  # type: ignore[attr-defined]
        guild.unban.assert_awaited_once()

        # Verify YogeshhBot.on_message stops at automod before AI responder runs
        bot.ai_responder.handle_message = AsyncMock(return_value=True)
        spam_msg = MagicMock(spec=discord.Message)
        spam_msg.id = 910
        spam_msg.guild = guild
        spam_msg.author = _make_member(30, "Regular", [], guild, top_pos=1)
        spam_msg.channel = ch
        spam_msg.content = "This contains badlinkword"
        spam_msg.delete = AsyncMock()
        await bot.on_message(spam_msg)
        spam_msg.delete.assert_awaited_once()
        bot.ai_responder.handle_message.assert_not_awaited()
    finally:
        await bot.close()

    # Reopen in a fresh bot instance to verify restart persistence
    bot2 = YogeshhBot(cfg)
    await bot2.setup_hook()
    try:
        assert await bot2.db.list_prohibited_words(500) == ["badlinkword"]
    finally:
        await bot2.close()
