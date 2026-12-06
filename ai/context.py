"""Server knowledge prompt, conversation context buffer, and deterministic fallbacks."""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Deque, Dict, List

from config import BotConfig


def build_system_prompt(cfg: BotConfig) -> str:
    """Build the YOGESHH INDUSTRIES assistant system prompt."""
    return (
        f"You are the official AI assistant for the **{cfg.server_name}** Discord server.\n"
        "Personality: Friendly, concise, helpful, and professional. Never spam or repeat yourself.\n\n"
        "Server Structure & Channels:\n"
        f"- Data: <#${cfg.text_channels.WELCOME}> (onboarding), <#${cfg.text_channels.BYEBYE}> (departures), "
        f"<#${cfg.text_channels.RULES}> (server rules), <#${cfg.text_channels.ANNOUNCEMENT}> (official updates).\n"
        f"- ServerFeed: <#${cfg.text_channels.SERVER_CHATS}> (main chat & AI), <#${cfg.text_channels.LINKS}> (links), "
        f"<#${cfg.text_channels.IMAGES}>, <#${cfg.text_channels.WALLPAPER}>.\n"
        "- ShoutBox: Voice lounges (The Plug, Slide In, No Cap, The Vault).\n"
        f"- Div : FFI: Text (<#${cfg.text_channels.FFI_CHATS}>, <#${cfg.text_channels.FFI_FILES}>, "
        f"<#${cfg.text_channels.FFI_RESULTS}>) and Voice (Off Duty 1, Off Duty 2, On Duty).\n"
        f"- Div : Dev: Text (<#${cfg.text_channels.DEV_CHATS}>, <#${cfg.text_channels.DEV_FILES}>, "
        f"<#${cfg.text_channels.DEV_VAULT}>) and Voice (Code, Eat, Sleep).\n\n"
        "Strict Boundaries:\n"
        "- You CANNOT execute moderation, configuration, or announcement commands on your own.\n"
        "- Never output @everyone or @here.\n"
        "- Never fabricate credentials, tokens, or private user information.\n"
        "- Keep replies focused and under 1200 characters unless asked for details."
    ).replace("<#$", "<#")


def build_fallback_response(user_message: str, cfg: BotConfig) -> str:
    """Provide a helpful offline/fallback response if the AI API is unavailable or rate-limited."""
    lower = user_message.lower()
    if any(k in lower for k in ("rule", "rules", "guideline")):
        return (
            f"Please review the official server rules in <#{cfg.text_channels.RULES}>. "
            "Be respectful, avoid spam and unauthorized Discord invites, and follow staff guidance."
        )
    if any(k in lower for k in ("channel", "where", "link", "image", "dev", "ffi", "voice")):
        return (
            f"**{cfg.server_name} Channel Guide:**\n"
            f"• Rules & Announcements: <#{cfg.text_channels.RULES}> & <#{cfg.text_channels.ANNOUNCEMENT}>\n"
            f"• General Chat: <#{cfg.text_channels.SERVER_CHATS}>\n"
            f"• Links & Media: <#{cfg.text_channels.LINKS}>, <#{cfg.text_channels.IMAGES}>, <#{cfg.text_channels.WALLPAPER}>\n"
            f"• Divisions: **Div : FFI** (<#{cfg.text_channels.FFI_CHATS}>) & **Div : Dev** (<#{cfg.text_channels.DEV_CHATS}>)"
        )
    if any(k in lower for k in ("yogeshh", "about", "server", "help")):
        return (
            f"Welcome to **{cfg.server_name}**! Check <#{cfg.text_channels.RULES}> for guidelines, "
            f"<#{cfg.text_channels.ANNOUNCEMENT}> for updates, and <#{cfg.text_channels.SERVER_CHATS}> to connect with members."
        )
    return (
        f"Our AI assistant is temporarily unavailable right now, so I'm replying in fallback mode. "
        f"For server updates check <#{cfg.text_channels.ANNOUNCEMENT}>, or ask a staff member for assistance."
    )


class ConversationMemory:
    """Bounded per-channel sliding conversation buffer for natural context."""

    def __init__(self, max_messages: int = 8) -> None:
        self.max_messages = max(2, max_messages)
        self._buffers: Dict[int, Deque[Dict[str, str]]] = defaultdict(
            lambda: deque(maxlen=self.max_messages)
        )

    def append_turn(self, channel_id: int, role: str, content: str) -> None:
        """Record a user or assistant message in the channel's rolling context."""
        cleaned = content.strip()
        if not cleaned:
            return
        self._buffers[channel_id].append({"role": role, "content": cleaned[:1000]})

    def get_history(self, channel_id: int) -> List[Dict[str, str]]:
        """Return a snapshot list of recent turns for a channel."""
        return list(self._buffers[channel_id])

    def clear_channel(self, channel_id: int) -> None:
        """Clear stored conversation context for a channel."""
        self._buffers.pop(channel_id, None)

