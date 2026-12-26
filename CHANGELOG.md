## [Unreleased]

<!-- New entries go here, through scripts/changelog_add.py — never under a released version. -->
<!-- Subsections, in order: Added / Changed / Fixed / Removed / Docs. -->

## [0.11.0] — 2026-12-25

### Added

- Group admins get a command menu, and the bot warns at start when privacy mode hides group voice notes from it
- Claude Code sessions keep their state in long memory: AGENTS.md says how, and two hooks remind to save it before compaction and how to recall it after
- Gherkin scenarios run with the tests, feeding real updates to the real dispatcher (pytest-bdd)

### Changed

- A private chat with no language chosen, an existing one included, takes the user's Telegram language on their next message, or English when the bot does not speak it
- Every group admin sees the provider choice; choosing Groq takes an admin off the free plan
- Groq Whisper detects the language of each voice note instead of translating it into the chat's language
- Logs keep refusals, dropped updates and polling restarts, and outlive a deploy in the host journal

### Fixed

- In a forum, the bot's answers stay in the topic of the message they answer, and a prompt takes its answer only from its own topic
- The bot's admin commands, `/stats` with its revenue among them, no longer answer inside a group
- In a group, cleanup, Obsidian notes and the account with its balance, stats and purchases point to the private chat, and a voice note's cleanup no longer draws on the speaker's private notes
- An anonymous group admin can open the settings, and a voice note or a question to GPT sent as the group gets a hint instead of silence
- In a group, someone who may not change its settings is told so instead of getting silence, and only the group's admins can press its settings buttons or set its GPT trigger
- An update the bot fails on gets a short answer instead of silence
- A voice note Groq fails on is transcribed by Wit.ai, with a note in the reply, instead of getting no answer
- A stored language the bot does not speak falls back to the default instead of breaking the settings
- The Obsidian Git setup button shows its result instead of silence
- A voice note Wit.ai fails on goes to Groq for a speaker off the free plan, and anyone else is told the service is unavailable instead of getting a generic error, or silence on WhatsApp
- Every request sent to Wit.ai counts against its monthly limit, an empty answer or a failure too, and a voice note goes to Wit.ai only when all its requests fit under the limit
- The admins get the Wit.ai usage alerts after any voice note, not only after one Wit.ai transcribed
- A payment made in a group confirms the tokens without the payer's balance

### Docs

- DEPLOY.md and ADMIN.md name the bot's service right, and DEPLOY.md reads its logs across deploys
- README says how to set the bot up in a group

## [0.10.0] — 2026-11-13

### Added

- `scripts/gate.sh` runs every CI check locally, in CI's order; a test keeps the two in step
- A runaway test can no longer take the machine down: the gate caps the tests at 2 GB without swap, and a hung test fails after 2 minutes
- Hypothesis fuzzes the WhatsApp webhook: unsigned and forged updates never reach the handlers
- SAST: Semgrep in the gate and CI, CodeQL in CI with its findings in the Security tab
- The gate and CI audit every pin of `uv.lock` for known vulnerabilities (pip-audit)
- `scripts/pre_release_qa.sh` runs the slow checks before a release, the gate and a CRAP limit for now; `release.sh` tags only a tree it passed
- Pre-release QA runs mutmut over the PII mask, billing, account linking and categorization; survivors and untested mutants only go down
- Pre-release QA starts the release image with MongoDB in a stack of its own and passes it only healthy and with no restarts a minute later
- `deploy/` dumps the database before a release, keeps the running release's compose file, and puts that release back when the new one does not hold
- Pull requests and releases build the image and scan its OS packages with Trivy; a fixable HIGH or CRITICAL stops a release

### Changed

- WhatsApp works through the linked Telegram account: its tokens, settings, vault and block; an unlinked number is told how to link
- WhatsApp users who hide their number behind a username get a reply that such accounts are not supported yet
- Releases are cut from `main` by `scripts/release.sh patch|minor|major` and ship as `vX.Y.Z` tags
- CHANGELOG entries go under `[Unreleased]` via `scripts/changelog_add.py`; the release picks the version
- The package is `evlampiy` instead of `src`: run `python -m evlampiy.main`
- Python 3.14 is pinned in `.python-version`
- All dependencies updated (pywa 4, FastAPI 0.162, Starlette 1, aiogram 3.31, beanie 2.2)
- CI lives in `.github/workflows/ci.yml` with pinned actions, a format check, shellcheck and a coverage floor that only goes up
- Tests run against a real MongoDB 8.0.3 (a testcontainers container locally, a service container in CI) instead of mongomock
- MongoDB is reached through pymongo's async client instead of the deprecated motor
- Every GitHub Action is pinned to a commit
- The containers the tests and pre-release QA start have memory caps of their own, swap included
- ty checks the tests as well as the package, in the gate and CI
- The GPT chat's provider formats moved from `ai_chat.py` to `ai/chat_formats.py`, apart from the calls
- A `vX.Y.Z` tag is what deploys: CI checks it, builds and pushes the image, rolls it out through `deploy/` and publishes a GitHub Release; the `release` branch no longer deploys

### Fixed

- Phone numbers stay out of the logs: linking, lockouts, WhatsApp replies and saved notes are logged by the Telegram user or the note
- A blocked user can no longer use the GPT chat or `/categorize`, as the admin guide always said
- The GPT chat no longer stops at a model's preamble when the same reply carries a tool call
- The GPT chat reaches Gemini and Anthropic through `LLM_API_BASE`, as cleanup and sorting already did
- The GPT chat masks names, phones and emails before they leave for a provider, as cleanup and sorting already did
- A tool call whose arguments a provider cut short no longer fails the next GPT chat turn on Gemini or Anthropic
- MongoDB comes back on its own after a crash or a reboot, as the bot already did
- MongoDB gets the 64000 open files it asks for: at Docker's default 1024 it aborted once its collections and indexes outgrew the limit
- The WhatsApp webhook stays off without `WHATSAPP_APP_SECRET`, where pywa accepted unsigned, forgeable updates; `/health` reports its state
- Services-isolation architecture tests matched no module and always passed; now they catch violations
- Tests replace `asyncio.sleep` only where the code under test looks it up: a process-wide patch ran pymongo's heartbeat hot until a run took 9 GB
- The HTTP app no longer serves `/docs`, `/redoc` and `/openapi.json` to anyone the proxy lets through
- The Gemini review workflow no longer splices the pull request's base branch into a shell command
- Local image builds no longer copy `tmp/`, `mutants/` and `.hypothesis/` into the image
- The bot's port is published on the host's loopback only: Docker opened it to the internet past the firewall; the WhatsApp webhook comes in through the TLS proxy
- Tests run on `Settings`' defaults, never the developer's `.env` or shell keys; a real vendor call needs `LIVE_VENDOR_TESTS=1`
- `/stats` and the revenue alerts count the Telegram Stars paid, not the tokens they bought; Stars are recorded from this release on
- A revenue milestone is announced on any payment that crosses it, not only on the month's first payment
- WhatsApp transcriptions count toward the Wit.ai monthly limit and stop at it, as Telegram's do
- Pre-release QA runs a mutant that died or timed out beside others again, alone, and starts mutation testing only with as many workers as the free memory fits
- The deploy trusts only the server's host key from the `SSH_KNOWN_HOSTS` secret, not whatever key answers
- The image installs the Debian security fixes its base image has not been rebuilt with yet; Trivy found two HIGH zlib CVEs
- Pre-release QA stops when the mutants' MongoDB dies instead of counting every later timeout as killed, and that MongoDB no longer outgrows its memory cap

### Removed

- The Codecov upload from CI: it had no token and nothing read it
- cosmic-ray, replaced by mutmut

### Docs

- `docs/GLOSSARY.md` names the project's own things, one word for each
- The docs describe the bot the code runs: provider chains, tiers, retries, the self-test, the event loop; the category vocabulary serves categorization only
- `GITHUB_TOKEN_SETUP.md` explains the OAuth App behind `GITHUB_CLIENT_ID` instead of a token the bot never read
- `DEPLOY.md` describes the tag release, the database dumps and the rollback, with a diagram of the pipeline
- The READMEs draw a voice message's path, list the engineering behind the bot and keep the configuration to the minimum, `.env.example` holding the rest

## [0.9.7] — 2026-07-15

### Added

- Optional `LLM_API_BASE` routes geo-blocked LLM providers (Groq/OpenRouter/Gemini/Anthropic/OpenAI) through a
  Cloudflare Worker under `cloudflare/llm-proxy/`; DeepSeek/Qwen stay direct

### Changed

- Deploy pushes the image to GHCR (`ghcr.io/yastcher/evlampiy_notes`, tagged `:<commit-sha>` + `:latest`) and the
  server pulls it, instead of shipping a gzipped `docker save` tarball over scp
- Deploy recreates only the bot container — MongoDB is no longer restarted on every release
- Deploy runs as an unprivileged SSH user (`SERVER_USER`, e.g. `yast`) instead of `root`; `DEPLOY_DIR` is configurable
- Bot container now runs as a non-root user (`appuser`, uid 1000) instead of root
- Both containers cap their json logs (10 MB × 3) so they can't fill the host disk; mongodb runs `--quiet` with a 30s healthcheck to stop per-connection log spam

### Fixed

- Deploy no longer runs `docker volume prune -f`
- The remote deploy script aborts on the first failing command (`set -euo pipefail`) instead of reporting success
- Deploy smoke-checks `/health` after rollout and fails with container logs if the bot doesn't come up
- Deploy smoke-check no longer `exit`s from inside the ssh heredoc, which made a successful deploy report failure
- Deploy removes superseded release images (`docker image prune -f` only drops dangling ones, so tagged `:<sha>`
  releases piled up ~1 GB each)
- Groq Whisper transcription now also honors `LLM_API_BASE` (it called `api.groq.com` directly, bypassing the proxy,
  so it stayed geo-blocked while Groq LLM already worked through it)

## [0.9.5] — 2026-06-19

### Fixed

- AI category replies wrapped in a markdown code fence (` ```json … ``` `) or surrounded by prose are now parsed,
  instead of slugifying the whole reply into a giant folder name
- Connecting an existing repository now seeds `inbox`/`trash`, so the inbox folder isn't deleted once its last note is
  categorized out
- Sanitize AI-suggested category names before using them as a repo path, so a stray newline or path separator no longer
  crashes categorization and strands the note in inbox

## [0.9.4] — 2026-06-17

### Added

- Connecting GitHub now lets you pick an existing repository or create a new one with a custom name (was always
  `obsidian-notes`)

## [0.9.3] — 2026-06-16

### Added

- Always-on `/health` endpoint (served even without WhatsApp) plus a docker-compose healthcheck for the app container
- PII (phones/emails/names) is masked before cleanup/categorization prompts reach external LLMs and restored in the
  response, so personal data no longer leaves in plaintext (152-ФЗ); optional `LOG_LLM_PAYLOADS` logs the masked payload

### Changed

- All MongoDB collections are now indexed on their query keys, with unique constraints on natural keys (was full
  collection scans on every message)

### Fixed

- Transcription offloads ffmpeg decode + synchronous Wit.ai calls to a worker thread, so one voice note no longer
  freezes the event loop shared by all users and the WhatsApp webhook
- Concurrent first-touch no longer creates duplicate user/credit/stats documents — creation goes through a race-safe
  `get_or_create` backed by the unique indexes
- Credit balances and usage counters mutate via atomic `$inc`/pipeline updates instead of read-modify-write, so
  concurrent voice messages no longer lose deductions
- Telegram-Stars payments are idempotent (deduped by charge id) — a redelivered `successful_payment` no longer
  double-credits
- A crash in one subsystem (Telegram polling or the HTTP/WhatsApp server) now restarts just that subsystem with
  backoff instead of tearing down the whole process

## [0.9.2] — 2026-06-06

### Changed

- Notes now live under a configurable base dir (`OBSIDIAN_BASE_DIR`, default `evlampiy`): new notes land in
  `<base>/inbox`, categories under `<base>/`, never in the repo root
- Categorization strongly prefers existing categories and routes obvious garbage to `<base>/trash` (seeded on repo init)

### Fixed

- Polling: `start_polling` retries on `TelegramNetworkError` with backoff instead of crashing the shared TaskGroup (and
  taking FastAPI/WhatsApp down with it)

## [0.9.1] — 2026-06-05

### Added

- Optional `TELEGRAM_API_BASE` to route the Bot API through a reverse proxy where `api.telegram.org` is blocked;
  Cloudflare Worker under `cloudflare/telegram-proxy/`

### Fixed

- `Settings` now ignores unknown env vars (`extra="ignore"`) so a `.env` shared with deploy tooling (`CLOUDFLARE_*`)
  no longer crashes startup
- Deploy: image name unified to `evlampiy_notes` across compose and CI (was mismatched, broke `docker compose up` with
  pull-access-denied)
- Deploy: SSH keepalive + `--remove-orphans` so the session survives the mongodb healthcheck wait (was `Broken pipe`,
  exit 255)
- OpenRouter default model → `google/gemma-4-31b-it:free` (old `gemma-3-27b-it:free` now returns 404, leaving cleanup
  silently uncleaned)
- Startup: a `TelegramNetworkError` from `set_my_commands` no longer crashes the whole app (shared TaskGroup) — command
  registration is now best-effort, polling starts regardless
- Self-test: voice upload is now best-effort, so a timed-out upload no longer swallows the text report

## [0.9.0] — 2026-04-13

### Added

- Bump script
- Architecture rule tests: `services/*` must not import aiogram / pywa / fastapi / src.telegram

### Fixed

- WhatsApp webhook init: `wa.setup_fastapi` does not exist in pywa; now `WhatsApp(server=app, ...)`
- MongoDB image pinned to `mongo:8.0.3`. Versions 8.0.5..8.0.20 and 8.2.x crash with SIGSEGV ~30s
  after startup on kernel 6.x + glibc 2.39+ hosts
- Selftest LLM-cleanup check now prepends `CLEANUP_PROMPT_BASE` (was sending raw text, false positive)
- Gemini-2.5 cleanup truncation: `thinkingConfig.thinkingBudget=0` disables hidden thinking-tokens

### Changed

- Telegram framework: python-telegram-bot v22 → aiogram v3.27
- WhatsApp framework: `pywa.WhatsApp` → `pywa_async.WhatsApp` (handlers became `await`-native)
- FastAPI runner: threading.Thread → `asyncio.TaskGroup` (single event loop)
- Type checker: mypy → ty (Astral)
- aiohttp pinned `>=3.13.4` (CVE)
- Architecture isolation roadmap (`.claude/plans/architecture-isolation.md`, PR1–PR7) closed:
  added `src/services/{stats,voice_pipeline,notes,settings,admin,payments,account_linking}_service.py`
  framework-agnostic services; `src/telegram/handlers/` is now a package with thin adapters per
  domain; `tests/{services,telegram}/` mirror the split; PTB-compat aliases removed from
  `tests/fixtures.py`

## [0.8.13] — 2026-04-13

### Added

- GPT tool calling for `/evlampiy` command: LLM can call `get_recent_notes`, `get_user_settings`, `get_categories`
  to answer based on real user data. Supports all 7 providers (OpenAI-compatible, Gemini, Anthropic)
- Strict mypy type checking (`strict = true`) with per-module overrides for untyped third-party libraries
- Bot-sender guard: `TypeHandler` at group=-1 rejects all updates from Telegram bot accounts via `effective_user.is_bot`
- PTB handler guards

### Changed

- `src/telegram/handlers.py` (774→217 lines): split into `settings_handlers.py`, `obsidian_handlers.py`,
  `account_handlers.py` by domain hub boundaries. Core routing stays in `handlers.py`
- Dockerfile: layer-cached dependency install via `uv.lock` (`--frozen --no-dev`), uv from official image
- `ai_client.py`: `global _http_client` replaced with `_HttpClientHolder` class
- `uv run mypy src` added as a required step in GitHub Actions CI pipeline
- `src/prompts.py`: LLM prompt strings centralized into a single module
- `src/types.py`: domain TypeAlias (`UserId`, `ChatId`, `MonthKey`, `Language`)
- Input parameters with `list[X]` replaced by `Sequence[X]` where the function does not mutate the collection;
  `dict[K,V]` replaced by `Mapping[K,V]` where only read

### Docs

- Architecture documentation (`docs/ARCHITECTURE.md`) and docs reorganization

## [0.8.12] — 2026-02-22

### Fixed

- DeepSeek API (`deepseek-chat`) added as primary AI provider for cleanup and categorization
- Qwen (Alibaba DashScope international) added as AI provider; fallback chain: deepseek → qwen → openrouter → gemini →
  groq
- "Setup Obsidian" button in `/obsidian` hub: creates `.obsidian/plugins/obsidian-git/data.json` in the repo with
  auto-pull pre-configured
- Empty response from AI provider (e.g. DeepSeek R1 returns empty `content`) now falls through to next provider in chain
  instead of silently stopping
- HTTP read timeout reduced to 45s per request to prevent reasoning models from stalling the chain for minutes
- Qwen removed from default fallback chain (config/implementation kept for manual selection)
- `no_fallback_keys` test fixture now also clears `deepseek_api_key` and `qwen_api_key`

## [0.8.11] — 2026-02-21

### Added

- Obsidian-git setup instructions shown in `/obsidian` hub when GitHub is connected (all 4 languages)

### Fixed

- OpenRouter default model changed to `deepseek/deepseek-r1-0528:free`
- AI provider errors now log response body (up to 300 chars) for easier diagnosis

## [0.8.10] — 2026-02-21

### Fixed

- `context` variable in `voice.py` shadowed the Telegram `context` parameter when storing recent transcriptions, causing
  `AttributeError: 'list' object has no attribute 'bot'`; renamed to `recent_context`
- OpenRouter default model `deepseek/deepseek-chat-v3-0324:free` returned 404; changed to `deepseek/deepseek-r1:free`
- Groq moved to end of LLM fallback chain; fallback order is now openrouter → gemini → groq
- `get_github_file` logged ERROR on 404 (e.g. `vocabulary.json` not yet created); now logs DEBUG for 404, ERROR for
  other failures

## [0.8.9] — 2026-02-21

### Fixed

- Wit.ai usage limit check was incorrectly comparing combined requests across all language apps against a single limit;
  each Wit.ai app (token) now has its own counter

### Changed

- Default LLM provider switched from Gemini to OpenRouter (`deepseek/deepseek-chat-v3-0324:free`) — accessible from
  Russia
- Wit.ai usage tracking is now per-language (per-token): each language app tracked independently with its own counter
  and alerts
- `auto_cleanup` setting now only controls Telegram/WhatsApp reply — Obsidian always receives cleaned text regardless
- `classify_note` now returns `(category, keywords)` tuple via JSON response instead of plain category string
- Cleanup transcript accepts `vocabulary` and `context` optional parameters

### Added

- Admin panel: LLM provider switcher (Categ / GPT) via inline keyboard — changes take effect immediately without
  restart; stored in MongoDB (`BotConfig`)
- Dual-save in Obsidian: notes contain cleaned text + `<!-- original ... -->` HTML comment with raw transcription when
  texts differ
- Recent transcription context: last 3 notes from the same chat (TTL 2h, keep last 5) are passed to the cleanup LLM for
  better context
- `vocabulary.json` in GitHub repo: auto-built from categorization keywords, merged per category (max 50 per category)
- Cleanup prompt now uses domain vocabulary and recent context for better transcription quality

## [0.8.0] — 2025

### Added

- Monetization: credits system, token billing, Telegram Stars payments
- VIP and Tester user tiers
- Monthly usage stats and admin alerts (Wit.ai 80%/95% thresholds, revenue milestones)
- Rate limiter for LLM providers with retry logic and fallback chain

### Changed

- Switched to Groq as transcription provider alongside Wit.ai (provider selection per chat)
- Added OpenRouter and Gemini as LLM provider options with fallback chains

## [0.7.0] — 2025

### Added

- WhatsApp integration via Meta Cloud API
- WhatsApp ↔ Telegram account linking
- End-to-end tests (TROPHY style: real DB with mongomock, mocks only at external boundaries)

## [0.6.0] — 2025

### Added

- GitHub OAuth integration
- Obsidian integration: save transcriptions to GitHub repo as markdown notes with frontmatter
- Auto-categorization: move notes to category folders in Obsidian repo
- AI-powered transcript cleanup (GPT)
- Multi-language support: Russian, English, Spanish, German (separate Wit.ai apps per language)

## [0.5.0] — 2025

### Added

- Groq transcription provider
- Admin panel with system stats
- Start menu and language selection flow

## [0.4.0] — 2024

### Added

- Telegram groups support
- Per-chat settings (language, command prefix)
- MongoDB for persistent storage

## [0.1.0] — 2024

### Added

- Initial Telegram bot with Wit.ai voice transcription
- Docker Compose setup
- GitHub Actions CI
