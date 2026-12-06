# YOGESHH INDUSTRIES — Official Discord Management Bot

A modular, asynchronous Python (`discord.py`) Discord server management, moderation, onboarding, AI interaction, and 5-channel audit logging bot built exclusively for **YOGESHH INDUSTRIES**.

---

## 1. Project Architecture

```text
Yogeshhh-Industry/
├── main.py                     # Bot entry point, intents, sequential message pipeline, extension loader
├── config.py                   # Central Category/Channel/Role IDs, AI/Mod thresholds, env validation
├── requirements.txt            # Pinned Python dependencies
├── pytest.ini                  # Pytest + pytest-asyncio configuration
├── .env.example                # Environment variable template (safe to commit)
├── .env                        # Local secrets & Role/Guild IDs (git-ignored)
├── database/
│   ├── __init__.py
│   └── db.py                   # Async SQLite persistence (warnings, mod logs, settings, exemptions, filter words)
├── logging_system/
│   ├── __init__.py
│   ├── base.py                 # Consistent embeds, secret redaction, dedup cache, extensible channel registry
│   ├── aud_mem.py              # aud-mem: member join, leave, nickname, role updates
│   ├── aud_mess.py             # aud-mess: delete, edit, bulk delete, automod message actions
│   ├── aud_voice.py            # aud-voice: voice join, leave, switch, server mute/deafen
│   ├── aud_sec.py              # aud-sec: warnings, timeouts, kicks, bans, unbans, security alerts
│   └── aud_bot.py              # aud-bot: startup, shutdown, command audits, AI failures, internal errors
├── utils/
│   ├── __init__.py
│   ├── permissions.py          # Role-ID-based permission checks & command decorators
│   └── validators.py           # Channel token resolver & mass-mention protection
├── events/
│   ├── __init__.py
│   ├── member_events.py        # Welcome (WELCOME), Goodbye (BYEBYE), member updates, join security hook
│   ├── message_events.py       # Message delete, edit, bulk delete listeners
│   └── voice_events.py         # Voice state tracking listener
├── commands/
│   ├── __init__.py
│   ├── messaging.py            # !mess announcement command
│   └── moderation_cmds.py      # !warn, !warnings, !timeout, !untimeout, !kick, !ban, !unban, !purge, !lock, !unlock + filter config
├── moderation/
│   ├── __init__.py
│   ├── engine.py               # AutoMod coordinator (Founder-only bypass, DB exemptions, progressive timeouts)
│   ├── anti_spam.py            # Sliding-window message flood & repeat detection
│   ├── anti_link.py            # Discord invite blocker & configurable URL domain filter
│   ├── content_filter.py       # Word-boundary prohibited word detector
│   └── security_monitor.py     # Join burst / new account alerts & privileged role change alerts
├── ai/
│   ├── __init__.py
│   ├── provider.py             # Modular AIProvider interface + GeminiProvider (default) & OpenAIProvider
│   ├── context.py              # YOGESHH INDUSTRIES knowledge prompt, rolling channel memory, offline fallbacks
│   └── responder.py            # Mention & SERVER-CHATS handler with cooldowns and sanitization
└── tests/                      # Automated unit & async integration test suites
```

### Message Processing Order (`YogeshhBot.on_message`)
1. Ignore DMs, bots, and non-configured guilds (when `GUILD_ID` is set).
2. Run **AutoMod** (`ModerationEngine.inspect_message`) first; stop immediately if flagged.
3. Resolve prefix commands (`!`). If valid, invoke the command and stop.
4. Otherwise, pass to **AIResponder** (`SERVER-CHATS` channel or direct `@bot` mention).

---

## 2. Installation

1. **Prerequisites:** Python `3.12+` and Git.
2. **Create and activate the virtual environment:**
   ```powershell
   python -m virtualenv .venv
   .\.venv\Scripts\Activate.ps1
   ```
3. **Install dependencies:**
   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

---

## 3. Environment Configuration

Copy `.env.example` to `.env` (already initialized locally and excluded by `.gitignore`) and populate:

```env
DISCORD_BOT_TOKEN=your_discord_bot_token
AI_API_KEY=your_google_gemini_api_key

GUILD_ID=your_server_id

ROLE_FOUNDER_ID=
ROLE_CO_FOUNDER_ID=
ROLE_MOD_ID=
ROLE_DEV_ID=
ROLE_GAMER_ID=
ROLE_DIV_DEV_ID=
ROLE_DIV_FFI_ID=
ROLE_THE_CIRCLE_ID=
```

> **Security Note:** Never commit `.env`, never hardcode tokens/keys in Python files, and never paste secrets into public logs. Unconfigured Role IDs remain `None` placeholders and never grant authorization.

---

## 4. Discord Developer Portal Setup

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications) and select your application.
2. Open **Bot**:
   - Generate/copy the Bot Token into `DISCORD_BOT_TOKEN` in `.env`.
   - **Enable Required Privileged Gateway Intents:**
     - **Server Members Intent** (`intents.members`) — required for welcome/goodbye, role/nickname audit logs, and join spike detection.
     - **Message Content Intent** (`intents.message_content`) — required for `!` prefix commands, AutoMod filters, and AI chat.
   - Leave **Presence Intent** disabled (`intents.presences = False`).
3. Open **OAuth2 -> URL Generator**:
   - Select scope: `bot`.
   - Select **only** the minimal required bot permissions (do **not** enable `Administrator`):
     - `View Channels`
     - `Send Messages`
     - `Embed Links`
     - `Read Message History`
     - `Manage Messages` (for `!purge` and AutoMod deletions)
     - `Moderate Members` (for `!timeout` / `!untimeout` and AutoMod timeouts)
     - `Kick Members`
     - `Ban Members`
     - `Manage Channels` (for `!lock` / `!unlock`)
     - `View Audit Log`
4. Invite the bot to **YOGESHH INDUSTRIES** and ensure the bot's highest role sits **above** roles it needs to moderate (`MOD`, `Dev`, `Gamer`, etc.).

---

## 5. Starting the Bot & Running Tests

- **Start the bot:**
  ```powershell
  .\.venv\Scripts\python.exe main.py
  ```
- **Run the automated test suite:**
  ```powershell
  .\.venv\Scripts\pytest.exe -v
  ```

---

## 6. Commands & Permission Matrix

Authorization strictly uses configured **Role IDs** in `config.py` / `.env` (`utils/permissions.py`):
- **Founder:** Full control (`OWNER_ONLY`, `SENSITIVE_CONFIG`, `MANAGEMENT`, `!mess`, `MODERATION`, and `AUTOMOD_BYPASS`).
- **Co-Founder:** Management privileges (`MANAGEMENT`, `!mess`, `MODERATION`), **without** `OWNER_ONLY`, `SENSITIVE_CONFIG`, or `AUTOMOD_BYPASS`.
- **MOD:** Moderation commands only (`MODERATION`). **No** `!mess` access and **no** `AUTOMOD_BYPASS`.
- **Dev, Gamer, Div: Dev, Div: FFI, The Circle, ordinary members:** No privileged commands.

| Command | Usage | Required Permission | Audit Channel |
| :--- | :--- | :--- | :--- |
| `!mess` | `!mess [#channel] <message>` (defaults to `#ANNOUNCEMENT`) | Founder, Co-Founder | `aud-bot` |
| `!warn` | `!warn @member <reason>` | Founder, Co-Founder, MOD | `aud-sec` |
| `!warnings` | `!warnings @member` | Founder, Co-Founder, MOD | — |
| `!clearwarnings` | `!clearwarnings @member [reason]` | Founder, Co-Founder | `aud-sec` |
| `!timeout` | `!timeout @member <10s..28d> <reason>` | Founder, Co-Founder, MOD | `aud-sec` |
| `!untimeout` | `!untimeout @member <reason>` | Founder, Co-Founder, MOD | `aud-sec` |
| `!kick` | `!kick @member <reason>` | Founder, Co-Founder, MOD | `aud-sec` |
| `!ban` | `!ban @member <reason>` | Founder, Co-Founder, MOD | `aud-sec` |
| `!unban` | `!unban <user_id_or_name> <reason>` | Founder, Co-Founder, MOD | `aud-sec` |
| `!purge` | `!purge <1-100> [reason]` | Founder, Co-Founder, MOD | `aud-mess` & `aud-sec` |
| `!lock` | `!lock [#channel] <reason>` | Founder, Co-Founder, MOD | `aud-sec` |
| `!unlock` | `!unlock [#channel] <reason>` | Founder, Co-Founder, MOD | `aud-sec` |
| `!addword` | `!addword <word_or_phrase>` | Founder, Co-Founder | `aud-sec` |
| `!removeword` | `!removeword <word_or_phrase>` | Founder, Co-Founder | — |
| `!listwords` | `!listwords` | Founder, Co-Founder, MOD | — |
| `!exempt` | `!exempt <antispam\|antilink\|content_filter> <channel\|role\|user> <id>` | Founder, Co-Founder | `aud-sec` |

---

## 7. Moderation Configuration

- **Defaults (`.env` / `config.py`):**
  - `ANTISPAM_MAX_MESSAGES=5` within `ANTISPAM_WINDOW_SECONDS=6`
  - `ANTISPAM_REPEAT_THRESHOLD=3`
  - `ANTISPAM_COOLDOWN_SECONDS=10`
  - `ANTILINK_BLOCK_INVITES=true`, `ANTILINK_ALLOW_NORMAL_URLS=true`
  - `#LINKS` (`1567437535490220155`) is exempt from invite/link filtering by default.
- **Word Filtering:** Stored persistently in SQLite (`prohibited_words` table) using word-boundary matching (`(?<!\w)term(?!\w)`) to prevent substring false positives.
- **Safety:** Automated moderation applies warnings and temporary progressive timeouts (5m / 15m) only; it never automatically bans members.

---

## 8. AI Configuration

- **Provider:** Modular `BaseAIProvider` in `ai/provider.py`, defaulting to `GeminiProvider` (`AI_PROVIDER=gemini`, `AI_MODEL=gemini-3.5-flash-lite`).
- **Interaction Scope:** Responds in `SERVER-CHATS` (`1567425150545043519`) or when `@bot` is mentioned elsewhere. Ignores prefix commands (`!`), enforces per-user cooldowns (`AI_COOLDOWN_SECONDS=5`), and sanitizes `@everyone`/`@here` and secrets.
- **Automated Community Messages:** Disabled by default (`COMMUNITY_MESSAGES_ENABLED=false`).
- **Resilience:** If `AI_API_KEY` is missing, rate-limited, or times out, failures are logged to `aud-bot` and the bot replies using deterministic server-guide fallbacks (`ai/context.py`).
- **Switching Providers:** Set `AI_PROVIDER=openai` and `AI_MODEL=gpt-4o-mini` (with `openai` installed and `AI_API_KEY` set) to use `OpenAIProvider`.

---

## 9. Troubleshooting

- **`Bot startup aborted ... DISCORD_BOT_TOKEN is missing.`**: Fill `DISCORD_BOT_TOKEN` in `.env`.
- **`Access denied` for Founder/Co-Founder/MOD**: Ensure the numeric Role IDs are set in `.env` (`ROLE_FOUNDER_ID`, `ROLE_CO_FOUNDER_ID`, `ROLE_MOD_ID`) and match your server roles.
- **Bot cannot read message content or detect joins**: Verify **Server Members Intent** and **Message Content Intent** are enabled in the Discord Developer Portal.
- **Audit logs not appearing in a channel**: Confirm the bot has `View Channels`, `Send Messages`, and `Embed Links` in all five `SystemLogs` channels (`aud-mem`, `aud-mess`, `aud-voice`, `aud-sec`, `aud-bot`).
- **Timeout/Kick/Ban fails with `Forbidden`**: Ensure the bot's role position in Server Settings -> Roles is higher than the target member's highest role.

