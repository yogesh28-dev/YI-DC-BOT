"""Phase 3 tests: central config, database initialization, role permissions, and bot foundation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List

import pytest

from config import (
    BotConfig,
    RoleConfig,
    ServerCategories,
    SystemLogChannels,
    TextChannels,
    VoiceChannels,
    load_config,
    validate_config,
)
from database.db import DatabaseManager
from main import YogeshhBot, build_intents, main
from utils.permissions import (
    PermissionAction,
    evaluate_member_permission,
    has_permission_for_roles,
)


@dataclass
class DummyRole:
    id: int
    name: str = "unrelated-name"


@dataclass
class DummyGuild:
    id: int


@dataclass
class DummyMember:
    id: int
    roles: List[DummyRole]
    guild: DummyGuild
    bot: bool = False


# ---------------------------------------------------------------------------
# 1. Central Server Configuration & Validation Tests
# ---------------------------------------------------------------------------


def test_server_channel_and_category_ids_match_spec() -> None:
    cats = ServerCategories()
    text = TextChannels()
    voice = VoiceChannels()
    logs = SystemLogChannels()

    assert cats.DATA == 1567436421751509063
    assert text.WELCOME == 1567436795610800169
    assert text.BYEBYE == 1567436838828900352
    assert text.RULES == 1567437040079999116
    assert text.ANNOUNCEMENT == 1567436934694043730

    assert cats.SERVER_FEED == 1567425150545043517
    assert text.SERVER_CHATS == 1567425150545043519
    assert text.LINKS == 1567437535490220155
    assert text.IMAGES == 1567438619386585199
    assert text.WALLPAPER == 1567453762707136573

    assert cats.SHOUT_BOX == 1567425150545043518
    assert voice.THE_PLUG == 1567439555810820128
    assert voice.SLIDE_IN == 1567439628078813265
    assert voice.NO_CAP == 1567439679542796308
    assert voice.THE_VAULT == 1567439814398320740

    assert cats.DIV_FFI == 1567443026911961212
    assert text.FFI_CHATS == 1567443136509124678
    assert text.FFI_FILES == 1567443240834310205
    assert text.FFI_RESULTS == 1567443369133740052
    assert voice.FFI_OFF_DUTY_1 == 1567443507105501314
    assert voice.FFI_OFF_DUTY_2 == 1567443568669495307
    assert voice.FFI_ON_DUTY == 1567443666602172548

    assert cats.DIV_DEV == 1567444629102534737
    assert text.DEV_CHATS == 1567445029692113008
    assert text.DEV_FILES == 1567445081273663531
    assert text.DEV_VAULT == 1567445196965159032
    assert voice.DEV_CODE == 1567445320990724126
    assert voice.DEV_EAT == 1567445341274636309
    assert voice.DEV_SLEEP == 1567445368218722384

    assert cats.SYSTEM_LOGS == 1567446599955648542
    assert logs.AUD_MEM == 1567446846161424434
    assert logs.AUD_MESS == 1567446900188123186
    assert logs.AUD_VOICE == 1567446959831121940
    assert logs.AUD_SEC == 1567447017729425539
    assert logs.AUD_BOT == 1567447072196661248
    assert len(logs.as_registry()) == 5


def test_default_policy_and_placeholders(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for var in (
        "DISCORD_BOT_TOKEN",
        "AI_API_KEY",
        "GUILD_ID",
        "ROLE_FOUNDER_ID",
        "ROLE_CO_FOUNDER_ID",
        "ROLE_MOD_ID",
        "ROLE_DEV_ID",
        "ROLE_GAMER_ID",
        "ROLE_DIV_DEV_ID",
        "ROLE_DIV_FFI_ID",
        "ROLE_THE_CIRCLE_ID",
    ):
        monkeypatch.delenv(var, raising=False)

    empty_env = tmp_path / ".env.empty"
    empty_env.write_text("", encoding="utf-8")
    cfg = load_config(env_path=empty_env)

    assert cfg.guild_id is None
    assert cfg.discord_bot_token is None
    assert cfg.roles.founder_id is None
    assert len(cfg.roles.missing_roles()) == 8

    assert cfg.ai.provider == "gemini"
    assert cfg.ai.chat_channel_id == TextChannels.SERVER_CHATS
    assert cfg.ai.community_messages_enabled is False

    assert cfg.moderation.antilink_allow_normal_urls is True
    assert cfg.moderation.antilink_block_invites is True
    assert TextChannels.LINKS in cfg.moderation.exempt_link_channel_ids

    result = validate_config(cfg)
    assert result.is_ready_for_runtime is False
    assert any("DISCORD_BOT_TOKEN" in err for err in result.errors)
    assert any("GUILD_ID" in warn for warn in result.warnings)


def test_validate_config_succeeds_when_token_set() -> None:
    cfg = BotConfig(discord_bot_token="dummy-test-token-value")
    result = validate_config(cfg)
    assert result.is_ready_for_runtime is True
    assert result.errors == []


# ---------------------------------------------------------------------------
# 2. Role Permission Matrix Tests
# ---------------------------------------------------------------------------


def _sample_roles() -> RoleConfig:
    return RoleConfig(
        founder_id=1001,
        co_founder_id=1002,
        mod_id=1003,
        dev_id=1004,
        gamer_id=1005,
        div_dev_id=1006,
        div_ffi_id=1007,
        the_circle_id=1008,
    )


def test_founder_has_full_control_and_automod_bypass() -> None:
    roles = _sample_roles()
    for action in PermissionAction:
        res = has_permission_for_roles([roles.founder_id], action, roles)  # type: ignore[list-item]
        assert res.allowed is True, f"Founder should be allowed {action}"


def test_co_founder_management_without_owner_or_bypass() -> None:
    roles = _sample_roles()
    cid = [roles.co_founder_id]  # type: ignore[list-item]

    assert has_permission_for_roles(cid, PermissionAction.MANAGEMENT, roles).allowed is True
    assert has_permission_for_roles(cid, PermissionAction.SEND_MESSAGE_CMD, roles).allowed is True
    assert has_permission_for_roles(cid, PermissionAction.MODERATION, roles).allowed is True

    assert has_permission_for_roles(cid, PermissionAction.OWNER_ONLY, roles).allowed is False
    assert has_permission_for_roles(cid, PermissionAction.SENSITIVE_CONFIG, roles).allowed is False
    assert has_permission_for_roles(cid, PermissionAction.AUTOMOD_BYPASS, roles).allowed is False


def test_mod_only_has_moderation_no_mess_or_bypass() -> None:
    roles = _sample_roles()
    mid = [roles.mod_id]  # type: ignore[list-item]

    assert has_permission_for_roles(mid, PermissionAction.MODERATION, roles).allowed is True
    assert has_permission_for_roles(mid, PermissionAction.SEND_MESSAGE_CMD, roles).allowed is False
    assert has_permission_for_roles(mid, PermissionAction.MANAGEMENT, roles).allowed is False
    assert has_permission_for_roles(mid, PermissionAction.SENSITIVE_CONFIG, roles).allowed is False
    assert has_permission_for_roles(mid, PermissionAction.OWNER_ONLY, roles).allowed is False
    assert has_permission_for_roles(mid, PermissionAction.AUTOMOD_BYPASS, roles).allowed is False


def test_non_staff_roles_have_no_privileged_permissions() -> None:
    roles = _sample_roles()
    non_staff_ids = [
        roles.dev_id,
        roles.gamer_id,
        roles.div_dev_id,
        roles.div_ffi_id,
        roles.the_circle_id,
        999999,
    ]
    for role_id in non_staff_ids:
        assert role_id is not None
        for action in (
            PermissionAction.OWNER_ONLY,
            PermissionAction.SENSITIVE_CONFIG,
            PermissionAction.MANAGEMENT,
            PermissionAction.SEND_MESSAGE_CMD,
            PermissionAction.MODERATION,
            PermissionAction.AUTOMOD_BYPASS,
        ):
            assert has_permission_for_roles([role_id], action, roles).allowed is False
        assert has_permission_for_roles([role_id], PermissionAction.MEMBER, roles).allowed is True


def test_unconfigured_placeholder_roles_never_authorize() -> None:
    placeholder_roles = RoleConfig()  # all None
    for action in (
        PermissionAction.OWNER_ONLY,
        PermissionAction.SENSITIVE_CONFIG,
        PermissionAction.MANAGEMENT,
        PermissionAction.SEND_MESSAGE_CMD,
        PermissionAction.MODERATION,
        PermissionAction.AUTOMOD_BYPASS,
    ):
        assert has_permission_for_roles([0, 1001, 1002, 1003], action, placeholder_roles).allowed is False


def test_member_evaluation_blocks_bots_and_wrong_guild() -> None:
    roles = _sample_roles()
    bot_member = DummyMember(id=1, roles=[DummyRole(id=1001, name="Founder")], guild=DummyGuild(id=50), bot=True)
    assert evaluate_member_permission(bot_member, PermissionAction.OWNER_ONLY, roles).allowed is False

    wrong_guild_member = DummyMember(id=2, roles=[DummyRole(id=1001)], guild=DummyGuild(id=99))
    assert (
        evaluate_member_permission(
            wrong_guild_member, PermissionAction.OWNER_ONLY, roles, guild_id_restriction=50
        ).allowed
        is False
    )

    valid_member = DummyMember(id=3, roles=[DummyRole(id=1001)], guild=DummyGuild(id=50))
    assert (
        evaluate_member_permission(
            valid_member, PermissionAction.OWNER_ONLY, roles, guild_id_restriction=50
        ).allowed
        is True
    )


# ---------------------------------------------------------------------------
# 3. Async Database Persistence Tests
# ---------------------------------------------------------------------------


async def test_database_initialization_and_crud(tmp_path: Path) -> None:
    db_file = tmp_path / "nested" / "test_bot.db"
    db = DatabaseManager(db_file)
    await db.initialize()

    try:
        assert db.is_connected is True
        assert await db.health_check() is True

        tables = await db.list_tables()
        assert tables == [
            "exemptions",
            "guild_settings",
            "moderation_logs",
            "prohibited_words",
            "warnings",
        ]

        # Warnings CRUD
        w1 = await db.add_warning(guild_id=10, user_id=200, moderator_id=100, reason="Spamming")
        w2 = await db.add_warning(guild_id=10, user_id=200, moderator_id=100, reason="Invite link")
        assert w2 > w1
        assert await db.count_active_warnings(10, 200) == 2
        warnings = await db.get_warnings(10, 200)
        assert len(warnings) == 2
        assert warnings[0]["reason"] == "Invite link"

        cleared = await db.clear_warnings(10, 200)
        assert cleared == 2
        assert await db.count_active_warnings(10, 200) == 0
        assert len(await db.get_warnings(10, 200, active_only=False)) == 2

        # Moderation log CRUD
        mod_id = await db.record_mod_action(
            guild_id=10,
            target_user_id=200,
            moderator_id=100,
            action="timeout",
            reason="Repeated spam",
            details="10m",
        )
        assert mod_id >= 1
        logs = await db.get_recent_mod_actions(10, target_user_id=200)
        assert len(logs) == 1
        assert logs[0]["action"] == "timeout"

        # Guild settings CRUD
        await db.set_setting(10, "ai_enabled", "true")
        await db.set_setting(10, "ai_enabled", "false")
        assert await db.get_setting(10, "ai_enabled") == "false"
        assert await db.get_setting(10, "nonexistent", "fallback") == "fallback"

        # Exemptions CRUD
        await db.add_exemption(10, "channel", TextChannels.LINKS, "antilink", created_by=100)
        exemptions = await db.list_exemptions(10, scope="antilink")
        assert len(exemptions) == 1
        assert await db.remove_exemption(10, "channel", TextChannels.LINKS, "antilink") == 1
        assert await db.list_exemptions(10, scope="antilink") == []
    finally:
        await db.close()

    assert db.is_connected is False

    # Reopen to confirm persistence across restarts
    db_reopened = DatabaseManager(db_file)
    await db_reopened.initialize()
    try:
        assert await db_reopened.get_setting(10, "ai_enabled") == "false"
        assert len(await db_reopened.get_recent_mod_actions(10)) == 1
    finally:
        await db_reopened.close()


# ---------------------------------------------------------------------------
# 4. Bot Foundation & Intents Tests
# ---------------------------------------------------------------------------


def test_intents_minimal_and_accurate() -> None:
    intents = build_intents()
    assert intents.guilds is True
    assert intents.guild_messages is True
    assert intents.voice_states is True
    assert intents.moderation is True
    assert intents.members is True
    assert intents.message_content is True
    assert intents.presences is False


async def test_bot_setup_hook_and_close(tmp_path: Path) -> None:
    cfg = BotConfig(
        discord_bot_token="dummy-token",
        database_path=tmp_path / "bot_setup.db",
    )
    bot = YogeshhBot(cfg)
    await bot.setup_hook()
    assert bot.db.is_connected is True
    assert await bot.db.health_check() is True
    await bot.close()
    assert bot.db.is_connected is False


def test_main_aborts_without_token(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("DISCORD_BOT_TOKEN", raising=False)
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "unused.db"))
    monkeypatch.setattr("main.load_config", lambda: BotConfig(discord_bot_token=None, database_path=tmp_path / "unused.db"))
    assert main() == 1

