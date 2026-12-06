"""Centralized configuration for the YOGESHH INDUSTRIES Discord management bot.

All Discord Category, Channel, Role, Guild, AI, Moderation, and Database settings
are defined here so no IDs or secrets are scattered across modules.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent


def _parse_optional_int(value: Optional[str]) -> Optional[int]:
    """Parse an integer from an environment variable string, returning None if empty."""
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    parsed = int(stripped)
    return parsed if parsed > 0 else None


def _parse_int(value: Optional[str], default: int) -> int:
    """Parse a positive integer from env or fall back to default."""
    if value is None or not value.strip():
        return default
    return int(value.strip())


def _parse_bool(value: Optional[str], default: bool) -> bool:
    """Parse a boolean flag from an environment string."""
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class ServerCategories:
    """Discord Category IDs for YOGESHH INDUSTRIES."""

    DATA: int = 1567436421751509063
    SERVER_FEED: int = 1567425150545043517
    SHOUT_BOX: int = 1567425150545043518
    DIV_FFI: int = 1567443026911961212
    DIV_DEV: int = 1567444629102534737
    SYSTEM_LOGS: int = 1567446599955648542


@dataclass(frozen=True)
class TextChannels:
    """Discord Text Channel IDs for YOGESHH INDUSTRIES."""

    # Data
    WELCOME: int = 1567436795610800169
    BYEBYE: int = 1567436838828900352
    RULES: int = 1567437040079999116
    ANNOUNCEMENT: int = 1567436934694043730

    # ServerFeed
    SERVER_CHATS: int = 1567425150545043519
    LINKS: int = 1567437535490220155
    IMAGES: int = 1567438619386585199
    WALLPAPER: int = 1567453762707136573

    # Div : FFI
    FFI_CHATS: int = 1567443136509124678
    FFI_FILES: int = 1567443240834310205
    FFI_RESULTS: int = 1567443369133740052

    # Div : Dev
    DEV_CHATS: int = 1567445029692113008
    DEV_FILES: int = 1567445081273663531
    DEV_VAULT: int = 1567445196965159032


@dataclass(frozen=True)
class VoiceChannels:
    """Discord Voice Channel IDs for YOGESHH INDUSTRIES."""

    # ShoutBox
    THE_PLUG: int = 1567439555810820128
    SLIDE_IN: int = 1567439628078813265
    NO_CAP: int = 1567439679542796308
    THE_VAULT: int = 1567439814398320740

    # Div : FFI
    FFI_OFF_DUTY_1: int = 1567443507105501314
    FFI_OFF_DUTY_2: int = 1567443568669495307
    FFI_ON_DUTY: int = 1567443666602172548

    # Div : Dev
    DEV_CODE: int = 1567445320990724126
    DEV_EAT: int = 1567445341274636309
    DEV_SLEEP: int = 1567445368218722384


@dataclass(frozen=True)
class SystemLogChannels:
    """Extensible mapping for the 5 configured SystemLogs channels."""

    AUD_MEM: int = 1567446846161424434
    AUD_MESS: int = 1567446900188123186
    AUD_VOICE: int = 1567446959831121940
    AUD_SEC: int = 1567447017729425539
    AUD_BOT: int = 1567447072196661248

    def as_registry(self) -> Dict[str, int]:
        """Return a logical-name to channel-ID registry so new log types can be added cleanly."""
        return {
            "aud-mem": self.AUD_MEM,
            "aud-mess": self.AUD_MESS,
            "aud-voice": self.AUD_VOICE,
            "aud-sec": self.AUD_SEC,
            "aud-bot": self.AUD_BOT,
        }


@dataclass(frozen=True)
class RoleConfig:
    """Configurable Discord Role IDs. Unconfigured IDs remain None (never fabricated)."""

    founder_id: Optional[int] = None
    co_founder_id: Optional[int] = None
    mod_id: Optional[int] = None
    dev_id: Optional[int] = None
    gamer_id: Optional[int] = None
    div_dev_id: Optional[int] = None
    div_ffi_id: Optional[int] = None
    the_circle_id: Optional[int] = None

    def as_dict(self) -> Dict[str, Optional[int]]:
        """Return a mapping of role labels to configured IDs."""
        return {
            "Founder": self.founder_id,
            "Co-Founder": self.co_founder_id,
            "MOD": self.mod_id,
            "Dev": self.dev_id,
            "Gamer": self.gamer_id,
            "Div: Dev": self.div_dev_id,
            "Div: FFI": self.div_ffi_id,
            "The Circle": self.the_circle_id,
        }

    def missing_roles(self) -> List[str]:
        """Return role names whose IDs are still placeholder/None."""
        return [name for name, role_id in self.as_dict().items() if role_id is None]


@dataclass(frozen=True)
class ModerationConfig:
    """Moderation policy thresholds and channel exemptions."""

    antispam_max_messages: int = 5
    antispam_window_seconds: int = 6
    antispam_repeat_threshold: int = 3
    antispam_cooldown_seconds: int = 10
    antilink_block_invites: bool = True
    antilink_allow_normal_urls: bool = True
    exempt_link_channel_ids: FrozenSet[int] = field(
        default_factory=lambda: frozenset({TextChannels.LINKS})
    )


@dataclass(frozen=True)
class AIConfig:
    """Modular AI interaction configuration."""

    provider: str = "gemini"
    model: str = "gemini-3.5-flash-lite"
    api_key: Optional[str] = None
    chat_channel_id: int = TextChannels.SERVER_CHATS
    community_messages_enabled: bool = False
    community_message_interval_minutes: int = 360
    cooldown_seconds: int = 5
    max_context_messages: int = 8


@dataclass(frozen=True)
class BotConfig:
    """Top-level immutable configuration container for the bot."""

    server_name: str = "YOGESHH INDUSTRIES"
    command_prefix: str = "!"
    environment: str = "development"
    log_level: str = "INFO"
    discord_bot_token: Optional[str] = None
    guild_id: Optional[int] = None
    database_path: Path = BASE_DIR / "data" / "yogeshh_bot.db"

    categories: ServerCategories = field(default_factory=ServerCategories)
    text_channels: TextChannels = field(default_factory=TextChannels)
    voice_channels: VoiceChannels = field(default_factory=VoiceChannels)
    log_channels: SystemLogChannels = field(default_factory=SystemLogChannels)
    roles: RoleConfig = field(default_factory=RoleConfig)
    moderation: ModerationConfig = field(default_factory=ModerationConfig)
    ai: AIConfig = field(default_factory=AIConfig)


@dataclass(frozen=True)
class ConfigValidationResult:
    """Structured result of configuration validation."""

    is_ready_for_runtime: bool
    errors: List[str]
    warnings: List[str]


def load_config(env_path: Optional[Path] = None) -> BotConfig:
    """Load configuration from environment variables (and optional .env file)."""
    target_env = env_path if env_path is not None else BASE_DIR / ".env"
    if target_env.exists():
        load_dotenv(dotenv_path=target_env, override=False)

    raw_db_path = os.getenv("DATABASE_PATH", "data/yogeshh_bot.db").strip()
    db_path = Path(raw_db_path)
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path

    token = (os.getenv("DISCORD_BOT_TOKEN") or "").strip() or None
    ai_key = (os.getenv("AI_API_KEY") or "").strip() or None

    roles = RoleConfig(
        founder_id=_parse_optional_int(os.getenv("ROLE_FOUNDER_ID")),
        co_founder_id=_parse_optional_int(os.getenv("ROLE_CO_FOUNDER_ID")),
        mod_id=_parse_optional_int(os.getenv("ROLE_MOD_ID")),
        dev_id=_parse_optional_int(os.getenv("ROLE_DEV_ID")),
        gamer_id=_parse_optional_int(os.getenv("ROLE_GAMER_ID")),
        div_dev_id=_parse_optional_int(os.getenv("ROLE_DIV_DEV_ID")),
        div_ffi_id=_parse_optional_int(os.getenv("ROLE_DIV_FFI_ID")),
        the_circle_id=_parse_optional_int(os.getenv("ROLE_THE_CIRCLE_ID")),
    )

    moderation = ModerationConfig(
        antispam_max_messages=_parse_int(os.getenv("ANTISPAM_MAX_MESSAGES"), 5),
        antispam_window_seconds=_parse_int(os.getenv("ANTISPAM_WINDOW_SECONDS"), 6),
        antispam_repeat_threshold=_parse_int(os.getenv("ANTISPAM_REPEAT_THRESHOLD"), 3),
        antispam_cooldown_seconds=_parse_int(os.getenv("ANTISPAM_COOLDOWN_SECONDS"), 10),
        antilink_block_invites=_parse_bool(os.getenv("ANTILINK_BLOCK_INVITES"), True),
        antilink_allow_normal_urls=_parse_bool(os.getenv("ANTILINK_ALLOW_NORMAL_URLS"), True),
    )

    ai_config = AIConfig(
        provider=(os.getenv("AI_PROVIDER") or "gemini").strip().lower(),
        model=(os.getenv("AI_MODEL") or "gemini-3.5-flash-lite").strip(),
        api_key=ai_key,
        chat_channel_id=_parse_int(os.getenv("AI_CHAT_CHANNEL_ID"), TextChannels.SERVER_CHATS),
        community_messages_enabled=_parse_bool(os.getenv("COMMUNITY_MESSAGES_ENABLED"), False),
        community_message_interval_minutes=_parse_int(
            os.getenv("COMMUNITY_MESSAGE_INTERVAL_MINUTES"), 360
        ),
        cooldown_seconds=_parse_int(os.getenv("AI_COOLDOWN_SECONDS"), 5),
        max_context_messages=_parse_int(os.getenv("AI_MAX_CONTEXT_MESSAGES"), 8),
    )

    return BotConfig(
        command_prefix=(os.getenv("COMMAND_PREFIX") or "!").strip() or "!",
        environment=(os.getenv("ENVIRONMENT") or "development").strip(),
        log_level=(os.getenv("LOG_LEVEL") or "INFO").strip().upper(),
        discord_bot_token=token,
        guild_id=_parse_optional_int(os.getenv("GUILD_ID")),
        database_path=db_path,
        roles=roles,
        moderation=moderation,
        ai=ai_config,
    )


def validate_config(cfg: BotConfig) -> ConfigValidationResult:
    """Validate structural integrity and required runtime secrets/placeholders."""
    errors: List[str] = []
    warnings: List[str] = []

    if not cfg.discord_bot_token:
        errors.append("DISCORD_BOT_TOKEN is missing.")

    # Verify all static channel and category IDs are unique positive snowflakes.
    all_ids: Dict[str, int] = {}
    for group_name, obj in (
        ("categories", cfg.categories),
        ("text_channels", cfg.text_channels),
        ("voice_channels", cfg.voice_channels),
        ("log_channels", cfg.log_channels),
    ):
        for field_name, val in obj.__dict__.items():
            label = f"{group_name}.{field_name}"
            if not isinstance(val, int) or val <= 0:
                errors.append(f"Invalid ID for {label}: {val!r}")
            elif val in all_ids.values():
                errors.append(f"Duplicate Discord ID detected at {label}: {val}")
            else:
                all_ids[label] = val

    if len(cfg.log_channels.as_registry()) != 5:
        errors.append("SystemLogs must contain the 5 configured audit channels.")

    if cfg.guild_id is None:
        warnings.append("GUILD_ID is not set (placeholder None); set it in .env for guild-scoped locks.")

    missing_roles = cfg.roles.missing_roles()
    if missing_roles:
        warnings.append(
            "Role IDs not configured (placeholder None): " + ", ".join(missing_roles)
        )

    if not cfg.ai.api_key:
        warnings.append("AI_API_KEY is missing; AI interactions will use fallback responses.")

    if cfg.ai.provider not in {"gemini", "openai"}:
        warnings.append(f"Unsupported AI_PROVIDER '{cfg.ai.provider}'; expected 'gemini' or 'openai'.")

    return ConfigValidationResult(
        is_ready_for_runtime=len(errors) == 0,
        errors=errors,
        warnings=warnings,
    )

