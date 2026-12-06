"""Entry point and bot foundation for YOGESHH INDUSTRIES Discord Management Bot."""

from __future__ import annotations

import logging
import sys
from typing import Iterable, Tuple

import discord
from discord.ext import commands

from ai.responder import AIResponder
from config import BotConfig, ConfigValidationResult, load_config, validate_config
from database.db import DatabaseManager
from logging_system.base import AuditHub
from moderation.engine import ModerationEngine
from moderation.security_monitor import SecurityMonitor

INITIAL_EXTENSIONS: Tuple[str, ...] = (
    "events.member_events",
    "events.message_events",
    "events.voice_events",
    "commands.messaging",
    "commands.moderation_cmds",
)


def configure_logging(level_name: str = "INFO") -> logging.Logger:
    """Configure structured root logging for console output without leaking secrets."""
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[logging.StreamHandler(sys.stdout)],
        force=True,
    )
    # Reduce noise from third-party libraries at INFO level.
    logging.getLogger("discord.http").setLevel(logging.WARNING)
    return logging.getLogger("yogeshh_bot")


def build_intents() -> discord.Intents:
    """Construct minimal required Gateway Intents.

    Privileged intents required in Discord Developer Portal:
    - Server Members Intent (intents.members)
    - Message Content Intent (intents.message_content)
    """
    intents = discord.Intents.none()
    intents.guilds = True
    intents.guild_messages = True
    intents.voice_states = True
    intents.moderation = True
    intents.members = True           # Privileged: welcome/goodbye, role/nick logs, join monitor
    intents.message_content = True   # Privileged: prefix commands, automod, AI chat
    return intents


class YogeshhBot(commands.Bot):
    """Core bot subclass owning configuration, database lifecycle, and extension loading."""

    def __init__(
        self,
        config: BotConfig,
        extensions: Iterable[str] = INITIAL_EXTENSIONS,
    ) -> None:
        super().__init__(
            command_prefix=commands.when_mentioned_or(config.command_prefix),
            intents=build_intents(),
            help_command=None,
            case_insensitive=True,
        )
        self.config: BotConfig = config
        self.db: DatabaseManager = DatabaseManager(config.database_path)
        self.audit: AuditHub = AuditHub(self, config)
        self.moderation_engine: ModerationEngine = ModerationEngine(self, config, self.db)
        self.security_monitor: SecurityMonitor = SecurityMonitor(self)
        self.ai_responder: AIResponder = AIResponder(self, config)
        self.logger: logging.Logger = logging.getLogger("yogeshh_bot")
        self._extension_names: Tuple[str, ...] = tuple(extensions)
        self.validation: ConfigValidationResult = validate_config(config)
        self._startup_logged: bool = False

    async def setup_hook(self) -> None:
        """Initialize database and load registered extensions before connecting to Gateway."""
        await self.db.initialize()
        self.logger.info("SQLite database initialized at %s", self.config.database_path)

        for warning in self.validation.warnings:
            self.logger.warning("Config warning: %s", warning)

        for ext in self._extension_names:
            if ext not in self.extensions:
                await self.load_extension(ext)
                self.logger.info("Loaded extension: %s", ext)

    async def on_ready(self) -> None:
        """Log successful Gateway connection."""
        user_display = f"{self.user} ({self.user.id})" if self.user else "Unknown"
        self.logger.info(
            "Connected as %s | Guilds: %d | Server target: %s",
            user_display,
            len(self.guilds),
            self.config.server_name,
        )
        if not self._startup_logged:
            self._startup_logged = True
            await self.audit.bot_log.log_startup(
                bot_name=str(self.user or self.config.server_name),
                bot_id=self.user.id if self.user else None,
                guild_count=len(self.guilds),
            )

    async def on_message(self, message: discord.Message) -> None:
        """Sequentially run AutoMod, prefix commands, and AI chat handling."""
        if message.guild is None or getattr(message.author, "bot", False):
            return

        if self.config.guild_id is not None and message.guild.id != self.config.guild_id:
            return

        outcome = await self.moderation_engine.inspect_message(message)
        if outcome.flagged:
            return

        ctx = await self.get_context(message)
        if ctx.valid:
            await self.invoke(ctx)
            return

        await self.ai_responder.handle_message(message)

    async def on_command_error(self, ctx: commands.Context, error: commands.CommandError) -> None:
        """Fallback error handler for commands without local/cog error handlers."""
        if hasattr(ctx.command, "on_error"):
            return
        if ctx.cog is not None and ctx.cog._get_overridden_method(ctx.cog.cog_command_error) is not None:
            return
        if isinstance(error, commands.CommandNotFound):
            return
        await self.audit.bot_log.log_internal_error(
            context=f"Command !{ctx.command.qualified_name if ctx.command else 'unknown'}",
            error_summary=str(error),
        )

    async def close(self) -> None:
        """Shut down Discord connection and close database safely."""
        try:
            if not self.is_closed() and self.user is not None:
                await self.audit.bot_log.log_shutdown(
                    bot_name=str(self.user),
                    bot_id=self.user.id,
                )
        except Exception as exc:
            self.logger.debug("Skipping shutdown audit log: %s", exc)
        try:
            await super().close()
        finally:
            await self.db.close()
            self.logger.info("Database connection closed cleanly.")


def main() -> int:
    """Load configuration, validate runtime readiness, and start the bot."""
    cfg = load_config()
    logger = configure_logging(cfg.log_level)
    validation = validate_config(cfg)

    for warning in validation.warnings:
        logger.warning("Config warning: %s", warning)

    if not validation.is_ready_for_runtime:
        for err in validation.errors:
            logger.error("Config error: %s", err)
        logger.error("Bot startup aborted due to missing/invalid required configuration.")
        return 1

    bot = YogeshhBot(cfg)
    assert cfg.discord_bot_token is not None
    bot.run(cfg.discord_bot_token, log_handler=None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

