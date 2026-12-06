"""AI interaction handler with cooldowns, context tracking, and graceful error fallbacks."""

from __future__ import annotations

import logging
import re
import time
from typing import Dict, Optional

import discord

from ai.context import ConversationMemory, build_fallback_response, build_system_prompt
from ai.provider import AIProviderError, BaseAIProvider, create_ai_provider
from config import BotConfig
from logging_system.base import sanitize_sensitive_text

logger = logging.getLogger("yogeshh_bot.ai.responder")

_MASS_PING_REPLACE_RE = re.compile(r"(?i)@(everyone|here)")


class AIResponder:
    """Handles mention-based and SERVER-CHATS conversational AI responses safely."""

    def __init__(
        self,
        bot: discord.Client,
        config: BotConfig,
        provider: Optional[BaseAIProvider] = None,
    ) -> None:
        self.bot = bot
        self.config = config
        self.provider: BaseAIProvider = provider or create_ai_provider(config.ai)
        self.memory = ConversationMemory(max_messages=config.ai.max_context_messages)
        self._user_cooldowns: Dict[int, float] = {}
        self._channel_last_reply: Dict[int, float] = {}

    def should_respond(self, message: discord.Message) -> bool:
        """Determine whether the bot should respond conversationally to this message."""
        if message.guild is None or getattr(message.author, "bot", False):
            return False

        if self.config.guild_id is not None and message.guild.id != self.config.guild_id:
            return False

        content = (message.content or "").strip()
        if not content:
            return False

        # Never treat prefix commands as AI chat prompts.
        if content.startswith(self.config.command_prefix):
            return False

        bot_user = getattr(self.bot, "user", None)
        mentioned = bot_user is not None and bot_user in getattr(message, "mentions", [])
        in_ai_channel = message.channel.id == self.config.ai.chat_channel_id

        return bool(mentioned or in_ai_channel)

    def _strip_bot_mention(self, content: str) -> str:
        bot_user = getattr(self.bot, "user", None)
        if bot_user is None:
            return content.strip()
        cleaned = re.sub(rf"<@!?{bot_user.id}>", "", content).strip()
        return cleaned

    def _on_cooldown(self, user_id: int, channel_id: int, *, now: Optional[float] = None) -> bool:
        ts = now if now is not None else time.monotonic()
        user_last = self._user_cooldowns.get(user_id)
        if user_last is not None and (ts - user_last) < self.config.ai.cooldown_seconds:
            return True
        ch_last = self._channel_last_reply.get(channel_id)
        if ch_last is not None and (ts - ch_last) < 1.5:
            return True
        return False

    def _sanitize_reply(self, text: str) -> str:
        safe = _MASS_PING_REPLACE_RE.sub("@\u200b\\1", text)
        safe = sanitize_sensitive_text(
            safe,
            secrets=(self.config.discord_bot_token, self.config.ai.api_key),
        )
        if len(safe) > 1950:
            safe = safe[:1947] + "..."
        return safe

    async def handle_message(self, message: discord.Message, *, now: Optional[float] = None) -> bool:
        """Generate and send an AI (or fallback) reply when appropriate. Returns True if replied."""
        if not self.should_respond(message):
            return False

        ts = now if now is not None else time.monotonic()
        if self._on_cooldown(message.author.id, message.channel.id, now=ts):
            return False

        prompt_text = self._strip_bot_mention(message.content or "")
        if not prompt_text:
            prompt_text = "Hello! How can you help me in YOGESHH INDUSTRIES?"

        self._user_cooldowns[message.author.id] = ts
        self._channel_last_reply[message.channel.id] = ts

        author_tag = getattr(message.author, "display_name", None) or getattr(message.author, "name", "Member")
        self.memory.append_turn(message.channel.id, "user", f"{author_tag}: {prompt_text}")

        system_prompt = build_system_prompt(self.config)
        history = self.memory.get_history(message.channel.id)

        used_fallback = False
        try:
            reply_text = await self.provider.generate_reply(
                system_prompt=system_prompt,
                messages=history,
            )
            self.memory.append_turn(message.channel.id, "assistant", reply_text)
        except AIProviderError as exc:
            used_fallback = True
            logger.warning("AI provider failure (%s): %s", self.provider.provider_name, exc)
            audit = getattr(self.bot, "audit", None)
            if audit is not None:
                await audit.bot_log.log_ai_failure(
                    provider=self.provider.provider_name,
                    error_summary=str(exc),
                    channel_display=f"<#{message.channel.id}> (`{message.channel.id}`)",
                )
            reply_text = build_fallback_response(prompt_text, self.config)

        safe_reply = self._sanitize_reply(reply_text)
        try:
            await message.reply(
                safe_reply,
                mention_author=False,
                allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=False),
            )
            return True
        except (discord.Forbidden, discord.HTTPException) as exc:
            logger.warning("Failed to send AI reply in channel %s: %s", message.channel.id, exc)
            return not used_fallback and False
