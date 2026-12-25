# Architecture

## Overview

Evlampiy Notes Bot is an async Python application that transcribes voice messages from Telegram and WhatsApp into text. It uses FastAPI for WhatsApp webhooks, aiogram for Telegram polling, MongoDB (via Beanie ODM) for persistence, and multiple AI providers with automatic fallback chains. The codebase follows domain-driven design with modular boundaries.

## Directory Structure

```
evlampiy/
├── telegram/               # Telegram bot (aiogram)
│   ├── handlers/           - Per-domain handler modules (PR6 of architecture-isolation)
│   │   ├── common.py       - Core handlers (/start, stats, hub router, GPT command conversation)
│   │   ├── settings.py     - Settings hub (/settings, language, provider, cleanup toggle)
│   │   ├── obsidian.py     - Obsidian hub (/obsidian, GitHub OAuth, categorization)
│   │   ├── account.py      - Account hub (/account, mystats, WhatsApp linking)
│   │   ├── admin.py        - Admin panel and user management (/admin)
│   │   ├── voice.py        - Voice message transcription handler
│   │   ├── errors.py       - A failed update: its record and a short answer
│   │   └── payments.py     - Telegram Stars payment integration
│   ├── bot.py              - Message sending utilities
│   ├── chat_params.py      - Chat ID extraction and admin checks
│   └── setup.py            - aiogram dispatcher + router builder, handler registration
├── whatsapp/               # WhatsApp Cloud API (pywa)
│   ├── handlers.py         - Voice message and account link handler
│   ├── client.py           - WhatsApp API client wrapper
│   └── app.py              - FastAPI webhook server
├── transcription/          # Speech-to-text service
│   ├── service.py          - Provider-agnostic transcription API
│   ├── wit_client.py       - Wit.ai integration (chunked audio)
│   └── groq_client.py      - Groq Whisper integration
├── services/               # Use-case layer (framework-agnostic, no aiogram/pywa)
│   ├── account_linking_service.py - WhatsApp `link <code>` flow (LinkOutcome)
│   ├── admin_service.py    - Role assignment, block/unblock, credits, user-id validation
│   ├── notes_service.py    - Toggle Obsidian sync / auto-categorize, run categorize_all
│   ├── payments_service.py - Token packages + award_tokens on successful Stars payment
│   ├── settings_service.py - Toggle auto-cleanup, persist transcription provider choice
│   ├── stats_service.py    - Admin /stats text builder
│   ├── voice_access.py     - Who may transcribe and what it costs, for both channels (ADR-001)
│   └── voice_pipeline.py   - Transcription → cleanup → Obsidian → categorize pipeline
├── ai/                     # LLM-client cross-cutting helpers
│   ├── _mask.py            - PII masking (<PHONE_N>/<EMAIL_N>/<NAME_N>) at the LLM boundaries (152-ФЗ, ADR-002)
│   └── chat_formats.py     - The GPT chat's provider formats: tool schemas, messages, reply parsing
├── ai_client.py            - Multi-provider LLM client with token bucket rate limiter
├── ai_chat.py              - Messages-based chat completion with tool calling support
├── tools.py                - Tool definitions and implementations for GPT tool calling
├── tool_calling.py         - Tool-calling conversation loop (execute → re-send)
├── account_linking.py      - Telegram ↔ WhatsApp linking with brute-force protection
├── categorization.py       - AI-powered note categorization into Obsidian folders
├── credits.py              - Token system, user tiers, credit deduction
├── wit_tracking.py         - Per-language monthly Wit.ai usage tracking
├── alerts.py               - Admin alerts (payments, usage thresholds, revenue)
├── mongo.py                - Beanie ODM initialization and common queries
├── config.py               - Pydantic-settings configuration from .env
├── const.py                - Constants (provider names, roles, limits)
├── llm_proxy.py            - Route geo-blocked LLM/transcription providers via LLM_API_BASE
├── types.py                - Domain type aliases (UserId, ChatId, Language, MonthKey)
├── dto.py                  - MongoDB document models (Beanie Documents)
├── localization.py         - Multi-language UI strings (en, ru, es, de)
├── prompts.py              - LLM prompt templates
├── transcript_cleanup.py   - AI-powered transcription text cleanup
├── github_api.py           - GitHub API client for Obsidian vault operations
├── github_oauth.py         - GitHub OAuth Device Flow authentication
├── obsidian.py             - Save transcriptions as markdown to GitHub repo
├── obsidian_layout.py      - Vault folder layout (base dir, inbox, trash, categories)
├── gpt_commands.py         - GPT chat command handler with tool calling
├── main.py                 - Application entry point (Telegram + FastAPI startup)
└── selftest.py             - Startup self-test: the sample voice through the pipeline, reported to admins
```

```
tests/
├── fixtures.py             - App fixtures (no fixtures in test files)
├── db_fixtures.py          - The test MongoDB: a container per session, a clean database per test
├── script_fixtures.py      - Fixtures for the repository's scripts (release, gate, pre-release QA)
├── bdd_steps.py            - Gherkin steps and their fixtures: real updates through the real dispatcher
├── bdd_voice_steps.py      - Gherkin steps about Wit and Groq: what they hear, how they fail, what is counted
├── bdd_language_steps.py   - Gherkin steps about a chat's language: the speaker's Telegram one, the chat's after
├── bdd_fakes.py            - The Bot API, Wit and Groq, faked at their edge for the scenarios
├── conftest.py             - Pytest configuration and plugin imports
├── features/               - Gherkin scenarios (pytest-bdd), each naming the ADR or spec it holds
├── test_scenarios.py       - Runs the scenarios in features/
├── test_architecture.py    - Domain isolation and import style rules (pytestarch)
├── test_api_contracts.py   - Handler registration, signatures, menu consistency
├── test_docs.py            - Link validation, ARCHITECTURE.md freshness, CHANGELOG format
├── services/               - Use-case service tests (no aiogram/pywa mocks)
│   └── test_*_service.py, test_voice_pipeline.py
├── telegram/               - Adapter-level handler tests (aiogram-shape mocks)
│   └── test_user_flow.py, test_admin.py, test_payments.py, ...
├── scripts/                - The repository's own scripts
│   └── test_*.py           - Release, changelog, gate, dependency audit, CRAP, stack smoke, pre-release QA, deploy
└── test_*.py               - Integration and unit tests for shared/infra code
```

## Data Flow

### Voice Message Processing

```
User sends voice message (Telegram or WhatsApp)
         │
         ▼
┌─────────────────────────────────────────────┐
│ 1. RECEIVE                                  │
│    telegram/handlers/voice.py or            │
│    whatsapp/handlers.py; a WhatsApp number  │
│    acts as its linked Telegram account      │
└─────────────────┬───────────────────────────┘
                  ▼
┌─────────────────────────────────────────────┐
│ 2. ADMIT (services/voice_access.py)         │
│    Blocked → refused                        │
│    Provider: Free → Wit.ai only; others →   │
│    their choice, Wit.ai, then Groq          │
│    No tokens left → refused                 │
└─────────────────┬───────────────────────────┘
                  ▼
┌─────────────────────────────────────────────┐
│ 3. TRANSCRIBE                               │
│    transcription/service.py                 │
│    Wit.ai: a note's requests come off the   │
│    monthly limit first, all or none         │
│    (ADR-005); chunks of 19.5 s, results     │
│    combined                                 │
│    Groq: send entire audio file             │
│    Groq fails → Wit; Wit fails → Groq above │
│    Free (ADR-003)                           │
└─────────────────┬───────────────────────────┘
                  ▼
┌─────────────────────────────────────────────┐
│ 4. OPTIONAL: AI CLEANUP (above Free)        │
│    transcript_cleanup.py via ai_client.py   │
│    Context: last 3 transcriptions (TTL 2h)  │
└─────────────────┬───────────────────────────┘
                  ▼
┌─────────────────────────────────────────────┐
│ 5. OPTIONAL: SAVE TO OBSIDIAN               │
│    obsidian.py → github_api.py              │
│    Dual-save: clean + raw in HTML comment   │
└─────────────────┬───────────────────────────┘
                  ▼
┌─────────────────────────────────────────────┐
│ 6. OPTIONAL: AUTO-CATEGORIZE                │
│    categorization.py via ai_client.py       │
│    Returns (category, keywords)             │
│    Moves note to folder, updates vocabulary │
└─────────────────┬───────────────────────────┘
                  ▼
┌─────────────────────────────────────────────┐
│ 7. SETTLE (services/voice_access.py)        │
│    ceil(duration / 20) tokens: free pool    │
│    first, then purchased; Groq use and      │
│    stats counted                            │
└─────────────────┬───────────────────────────┘
                  ▼
┌─────────────────────────────────────────────┐
│ 8. RESPOND                                  │
│    Send transcription back to user          │
└─────────────────────────────────────────────┘
```

Once the pipeline returns, with a text, silence or a refusal, the handler checks the Wit usage
alerts (ADR-005).

### LLM Request Flow

```
ai_client.py receives request with preferred provider
         │
         ▼
    Rate limiter (token bucket) checks capacity
         │
    ┌────┴────┐
    │ OK      │ Rate limited
    ▼         ▼
  Send    Retry: 3 attempts, waits of 2 s and 4 s
  request      │
    │     ┌────┴────┐
    │     │ OK      │ Still limited
    │     ▼         ▼
    │   Send     Next provider in fallback chain
    │   request  primary, then deepseek → openrouter → gemini → groq
    │                │
    │           All exhausted → RateLimitError
    ▼
  Return response
```

## External Services

| Service | Purpose | Module | Free Tier Limit |
|---------|---------|--------|-----------------|
| Wit.ai | Primary speech-to-text | `transcription/wit_client.py` | 500 req/month per language |
| Groq Whisper | Fallback speech-to-text | `transcription/groq_client.py` | 7,200 sec/day |
| DeepSeek | LLM, first in the fallback chain | `ai_client.py` | 60 RPM |
| OpenRouter | LLM fallback | `ai_client.py` | 10 RPM |
| Google Gemini | Default primary LLM (cleanup, categorize, GPT chat) | `ai_client.py`, `ai_chat.py` | 15 RPM |
| Groq LLM | LLM fallback | `ai_client.py` | 30 RPM |
| GitHub API | Obsidian vault sync | `github_api.py` | 5,000 req/hour |
| Telegram Bot API | Messaging, file downloads | `telegram/` | Polling, no hard limit |
| WhatsApp Cloud API | Messaging, media | `whatsapp/` | Business API limits |
| MongoDB | Persistence | `mongo.py`, `dto.py` | Self-hosted |

## Rate Limits & Quotas

### Account Linking

Brute-force protection for Telegram ↔ WhatsApp linking.

| Parameter | Value | Source |
|-----------|-------|--------|
| Code length | 6 digits | `account_linking.py:LINK_CODE_LENGTH` |
| Code TTL | 5 minutes | `account_linking.py:LINK_CODE_TTL_SECONDS` |
| Max attempts | 5 per phone | `account_linking.py:LINK_MAX_ATTEMPTS` |
| Lockout duration | 5 minutes | `account_linking.py:LINK_LOCKOUT_SECONDS` |

### AI Providers (Token Bucket)

Each provider has an independent token bucket with per-minute capacity.

| Provider | RPM | Source |
|----------|-----|--------|
| DeepSeek | 60 | `ai_client.py:_PROVIDER_LIMITS` |
| Qwen | 60 | `ai_client.py:_PROVIDER_LIMITS` |
| Groq | 30 | `ai_client.py:_PROVIDER_LIMITS` |
| Gemini | 15 | `ai_client.py:_PROVIDER_LIMITS` |
| OpenRouter | 10 | `ai_client.py:_PROVIDER_LIMITS` |

Retry strategy: 3 attempts, with waits of 2 s and 4 s between them. If all of them fail, the request falls through to the next provider in the chain.

Fallback chains, one for categorization and cleanup, one for the GPT chat: the primary
(`CATEGORIZATION_PROVIDER` / `GPT_PROVIDER`, gemini by default, or the one the admin panel
stores in `BotConfig`: openrouter, gemini or groq), then the rest of
deepseek → openrouter → gemini → groq, fixed in `ai_client.py`. A provider without a key is skipped.

### Wit.ai Usage

| Parameter | Value | Source |
|-----------|-------|--------|
| Monthly limit | 500 req per language | `config.py:WIT_FREE_MONTHLY_LIMIT` |
| Languages tracked | en, ru, es, de (independent counters) | `wit_tracking.py` |
| Warning alert | 80% usage | `alerts.py` |
| Critical alert | 95% usage | `alerts.py` |
| Counted | Every request sent, on both channels, an empty answer or a failed one too | `transcription/service.py` |
| Taken | All of a voice note's requests before the first is sent, or none | `wit_tracking.py:reserve_wit_requests` |
| On exhaustion | Free: refused; other tiers: Groq Whisper | `services/voice_access.py:select_provider` |

### User Tokens

| Parameter | Value | Source |
|-----------|-------|--------|
| Token cost | 1 token = 20 seconds of audio | `const.py:SECONDS_PER_TOKEN` |
| Free tier | 10 tokens/month | `config.py:FREE_MONTHLY_TOKENS` |
| Deduction order | Free pool first, then purchased | `credits.py` |
| Purchase method | Telegram Stars (4 packages) | `services/payments_service.py` |
| WhatsApp | Spends the linked Telegram account's tokens (ADR-001) | `services/voice_access.py` |

### User Tiers

| Tier (`UserTier`) | Transcription | Provider | Tokens |
|------|--------------|----------|--------|
| VIP (admins too) | Unlimited | Wit.ai; Groq by choice, past the Wit limit or when Wit fails | Not spent |
| Tester | Unlimited | Wit.ai; Groq by choice, past the Wit limit or when Wit fails | Not spent |
| Paid | Token-based | Wit.ai; Groq by choice, past the Wit limit or when Wit fails | Purchased via Stars |
| Free | 10/month | Wit.ai only | Purchasable |

Blocked is a role, not a tier: a blocked user gets no voice transcription (Telegram or
WhatsApp), no GPT chat and no `/categorize`.

## Engineering Decisions

### DDD with Modular Structure

The codebase is organized by domain (`telegram/`, `whatsapp/`, `transcription/`) rather than by technical layer. Each platform handler is self-contained, while shared services (`credits`, `ai_client`, `categorization`) live at the `evlampiy/` root level. This keeps related logic together and makes it easy to add new platforms.

### Trophy Testing

Tests run against a real MongoDB — the image production runs, in a container testcontainers starts for the session (CI uses a service container of the same image) — and real application logic. Mocks are applied only at external I/O boundaries: HTTP APIs (Wit.ai, Groq, GitHub, LLM providers), Telegram Bot API, and WhatsApp Cloud API. This catches integration bugs that unit-test-heavy approaches miss. All fixtures live in fixture modules (`tests/fixtures.py` for the app, `tests/db_fixtures.py` for the database, `tests/script_fixtures.py` for the repository's scripts, `tests/bdd_steps.py`, `tests/bdd_voice_steps.py` and `tests/bdd_language_steps.py` for the Gherkin steps) — test files have zero fixture definitions. Gherkin scenarios in `tests/features/` feed real updates to the real dispatcher, with the Bot API, Wit and Groq faked at their edge.

In addition to integration tests, four contract test suites guard structural invariants:

- **`test_architecture.py`** — pytestarch rules enforce domain isolation (telegram ↔ whatsapp never import each other, transcription is channel-independent) and stdlib import style (`import datetime`, not `from datetime import ...`).
- **`test_api_contracts.py`** — every command in `COMMAND_HANDLERS` is async with `(update, context)` signature; all `BOT_COMMANDS` / `ADMIN_COMMANDS` menu entries map to registered handlers; all callback query handlers exist; `/health` endpoint returns expected schema.
- **`test_docs.py`** — all internal markdown links resolve to existing files; every `.py` file in `evlampiy/` is listed in `ARCHITECTURE.md` (and vice versa); all READMEs have a Documentation table; CHANGELOG subsection names are from the allowed set; README badges show the coverage floor CI enforces and point at an existing workflow.
- **`scripts/test_gate.py`** — `scripts/gate.sh` runs exactly the checks of the CI job, in its order, and a failed check fails the gate without skipping the rest.

The WhatsApp webhook is fuzzed with Hypothesis (`test_whatsapp_webhook.py`): unsigned and forged updates are refused and never reach the handlers, and a signed update of any shape is handled without an exception.

### Token Bucket Rate Limiting

Each LLM provider has a per-minute token bucket (`ai_client.py`). When a bucket is empty, the request retries with exponential backoff. If still rate-limited after 3 retries, it falls through to the next provider in the fallback chain. This provides resilience against free-tier rate limits without manual intervention.

### Multi-Provider Fallback Chains

Two independent chains exist: one for categorization and cleanup, one for the GPT chat. Each starts with its primary (gemini by default) and goes on through the rest of `deepseek → openrouter → gemini → groq`. The admin panel switches the primary at runtime (stored in MongoDB `BotConfig`) without restart; the tail is fixed in code.

### Brute-Force Protection for Account Linking

Telegram ↔ WhatsApp linking uses time-limited 6-digit codes with per-phone attempt tracking. After 5 failed attempts, the phone is locked out for 5 minutes. Codes expire after 5 minutes regardless.

### Tiered Access Model

Free users get Wit.ai only (no Groq fallback, no provider choice). This keeps costs predictable for the free tier. Paid users unlock Groq fallback and manual provider selection via `/settings`.

### Async Throughout

The entire stack is async: FastAPI for WhatsApp webhooks, aiogram for Telegram polling, httpx for outbound HTTP, and Beanie (on pymongo's async client) for MongoDB. The entry point (`main.py`) runs Telegram polling and the HTTP server as two supervised asyncio tasks in one event loop, so one that fails restarts without taking the other down.

### Context-Aware Cleanup

The AI cleanup step receives the last 3 transcriptions from the same chat (TTL 2 hours) as context. This allows the LLM to resolve ambiguous words from the surrounding topic. The per-category vocabulary (`vocabulary.json`) serves categorization only.
