"""Telegram application setup: handler registration and bot initialization."""

import asyncio
import logging
import typing

from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.exceptions import TelegramNetworkError
from aiogram.filters import Command
from aiogram.fsm.strategy import FSMStrategy
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllChatAdministrators,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
    CallbackQuery,
    Message,
    TelegramObject,
    Update,
)

from evlampiy.alerts import register_admin_bot
from evlampiy.config import settings
from evlampiy.gpt_commands import evlampiy_command
from evlampiy.mongo import adopt_chat_language
from evlampiy.selftest import run_selftest
from evlampiy.telegram.chat_params import get_chat_id, is_private_chat, is_sent_as_the_chat, language_from_telegram
from evlampiy.telegram.handlers import (
    account as account_handlers,
)
from evlampiy.telegram.handlers import (
    admin,
)
from evlampiy.telegram.handlers import (
    common as handlers,
)
from evlampiy.telegram.handlers import (
    obsidian as obsidian_handlers,
)
from evlampiy.telegram.handlers import (
    settings as settings_handlers,
)
from evlampiy.telegram.handlers.common import GptCommandStates
from evlampiy.telegram.handlers.errors import on_update_error
from evlampiy.telegram.handlers.payments import (
    balance_command,
    buy_command,
    buy_package_callback,
    handle_pre_checkout,
    handle_successful_payment,
)
from evlampiy.telegram.handlers.voice import from_voice_to_text

logger = logging.getLogger(__name__)

COMMAND_HANDLERS: dict[str, typing.Callable[..., typing.Awaitable[typing.Any]]] = {
    "start": handlers.start,
    "settings": settings_handlers.settings_hub,
    "obsidian": obsidian_handlers.obsidian_hub,
    "account": account_handlers.account_hub,
    "choose_your_language": settings_handlers.choose_language,
    "enter_your_command": handlers.enter_your_command,
    "evlampiy": evlampiy_command,
    "connect_github": obsidian_handlers.connect_github,
    "toggle_obsidian": obsidian_handlers.toggle_obsidian,
    "disconnect_github": obsidian_handlers.disconnect_github,
    "buy": buy_command,
    "balance": balance_command,
    "mystats": account_handlers.mystats_command,
    "stats": handlers.stats_command,
    "admin": admin.admin_hub,
    "add_vip": admin.add_vip_command,
    "remove_vip": admin.remove_vip_command,
    "add_tester": admin.add_tester_command,
    "remove_tester": admin.remove_tester_command,
    "add_credits": admin.add_credits_command,
    "block": admin.block_command,
    "unblock": admin.unblock_command,
    "toggle_categorize": obsidian_handlers.toggle_categorize,
    "categorize": obsidian_handlers.categorize_all,
    "link_whatsapp": account_handlers.link_whatsapp,
    "unlink_whatsapp": account_handlers.unlink_whatsapp,
}

BOT_COMMANDS = {
    "en": [
        BotCommand(command="start", description="Start work"),
        BotCommand(command="settings", description="⚙️ Settings"),
        BotCommand(command="obsidian", description="📝 Notes"),
        BotCommand(command="account", description="💰 Account"),
    ],
    "ru": [
        BotCommand(command="start", description="Начать работу"),
        BotCommand(command="settings", description="⚙️ Настройки"),
        BotCommand(command="obsidian", description="📝 Заметки"),
        BotCommand(command="account", description="💰 Аккаунт"),
    ],
    "es": [
        BotCommand(command="start", description="Iniciar"),
        BotCommand(command="settings", description="⚙️ Configuración"),
        BotCommand(command="obsidian", description="📝 Notas"),
        BotCommand(command="account", description="💰 Cuenta"),
    ],
    "de": [
        BotCommand(command="start", description="Starten"),
        BotCommand(command="settings", description="⚙️ Einstellungen"),
        BotCommand(command="obsidian", description="📝 Notizen"),
        BotCommand(command="account", description="💰 Konto"),
    ],
}

ADMIN_COMMANDS = [
    BotCommand(command="admin", description="🔧 Admin panel"),
    BotCommand(command="stats", description="📊 System stats"),
    BotCommand(command="add_vip", description="⭐ Add VIP user"),
    BotCommand(command="remove_vip", description="⭐ Remove VIP user"),
    BotCommand(command="add_tester", description="🧪 Add tester"),
    BotCommand(command="remove_tester", description="🧪 Remove tester"),
    BotCommand(command="add_credits", description="💰 Add credits to user"),
    BotCommand(command="block", description="🚫 Block user"),
    BotCommand(command="unblock", description="✅ Unblock user"),
]


class BotSenderRejectMiddleware(BaseMiddleware):
    """Outer middleware that drops updates originating from another Telegram bot.

    Equivalent to PTB's `TypeHandler(group=-1)` + `ApplicationHandlerStop` pattern.
    """

    async def __call__(
        self,
        handler: typing.Callable[[TelegramObject, dict[str, typing.Any]], typing.Awaitable[typing.Any]],
        event: TelegramObject,
        data: dict[str, typing.Any],
    ) -> typing.Any:
        if isinstance(event, Update):
            inner = event.event
            user = getattr(inner, "from_user", None)
            # An anonymous admin writes as its group from a placeholder bot, and the handlers decide;
            # a post as a channel has no admin behind it, so it goes like any other bot's (ADR-004).
            bot_sender = user is not None and getattr(user, "is_bot", False)
            if bot_sender and not (isinstance(inner, Message) and is_sent_as_the_chat(inner)):
                logger.info("Dropped an update from a bot sender: update_id=%s, user_id=%s", event.update_id, user.id)
                return UNHANDLED
        return await handler(event, data)


class TelegramLanguageMiddleware(BaseMiddleware):
    """Outer middleware that gives a private chat with none of the bot's languages its person's Telegram one.

    Only a private chat: the bot reads every message of a group, and its members get no settings from it (ADR-006).
    """

    async def __call__(
        self,
        handler: typing.Callable[[TelegramObject, dict[str, typing.Any]], typing.Awaitable[typing.Any]],
        event: TelegramObject,
        data: dict[str, typing.Any],
    ) -> typing.Any:
        if isinstance(event, Update):
            inner = event.event
            if isinstance(inner, Message | CallbackQuery) and inner.from_user and is_private_chat(inner):
                language = language_from_telegram(inner.from_user.language_code)
                if language is not None:
                    await adopt_chat_language(get_chat_id(inner), language)
        return await handler(event, data)


# What a group admin can run in a group; the rest of the menu is the speaker's own (ADR-004).
_GROUP_ADMIN_COMMAND_NAMES = ("start", "settings")


async def setup_bot_commands(bot: Bot) -> None:
    """Register localized bot command menus and admin scopes."""
    for lang_code, commands in BOT_COMMANDS.items():
        await bot.set_my_commands(
            commands,
            scope=BotCommandScopeAllPrivateChats(),
            language_code=lang_code if lang_code != "en" else None,
        )
        await bot.set_my_commands(
            [command for command in commands if command.command in _GROUP_ADMIN_COMMAND_NAMES],
            scope=BotCommandScopeAllChatAdministrators(),
            language_code=lang_code if lang_code != "en" else None,
        )

    for admin_id in settings.admin_user_ids:
        admin_commands = BOT_COMMANDS["en"] + ADMIN_COMMANDS
        await bot.set_my_commands(
            admin_commands,
            scope=BotCommandScopeChat(chat_id=int(admin_id)),
        )


def build_router() -> Router:
    """Build aiogram Router with all command and callback handlers."""
    router = Router()

    for command_name, command_handler in COMMAND_HANDLERS.items():
        router.message.register(command_handler, Command(command_name))

    router.callback_query.register(settings_handlers.lang_buttons, F.data.startswith("set_lang_"))
    router.callback_query.register(settings_handlers.provider_buttons, F.data.startswith("set_prov_"))
    # Conversation entry point for /enter_your_command via hub button
    router.callback_query.register(handlers.enter_your_command_from_hub, F.data == "hub_gpt_command")
    router.callback_query.register(handlers.hub_callback_router, F.data.startswith("hub_"))
    router.callback_query.register(admin.admin_callback_router, F.data.startswith("adm_"))
    router.callback_query.register(buy_package_callback, F.data.startswith("buy_pkg_"))
    # GitHub connect: repo selection buttons (existing repo or "create new")
    router.callback_query.register(
        obsidian_handlers.pick_repo_callback,
        F.data.startswith(obsidian_handlers.REPO_PICK_PREFIX),
    )

    # Voice / audio messages
    router.message.register(from_voice_to_text, F.voice | F.audio)

    # Payments
    router.pre_checkout_query.register(handle_pre_checkout)
    router.message.register(handle_successful_payment, F.successful_payment)

    # Conversation: text input while in WAITING_FOR_COMMAND state
    router.message.register(
        handlers.handle_command_input,
        GptCommandStates.waiting,
        F.text,
        ~F.text.startswith("/"),
    )
    # Conversation: new-repo name input during the GitHub connect flow
    router.message.register(
        obsidian_handlers.handle_repo_name_input,
        obsidian_handlers.GithubRepoStates.waiting_for_name,
        F.text,
        ~F.text.startswith("/"),
    )

    return router


def build_dispatcher() -> Dispatcher:
    """Build aiogram Dispatcher with middleware and routers."""
    # A forum's topics keep their own input states: a prompt answered in another topic is not its answer (ADR-004).
    dp = Dispatcher(fsm_strategy=FSMStrategy.USER_IN_TOPIC)
    dp.update.outer_middleware(BotSenderRejectMiddleware())
    dp.update.outer_middleware(TelegramLanguageMiddleware())
    dp.errors.register(on_update_error)
    dp.include_router(build_router())
    return dp


def build_bot() -> Bot:
    """Build aiogram Bot, optionally routing the API through a reverse proxy."""
    session = (
        AiohttpSession(api=TelegramAPIServer.from_base(settings.telegram_api_base))
        if settings.telegram_api_base
        else None
    )
    return Bot(
        token=settings.telegram_bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=None),
    )


_POLLING_RETRY_DELAY_SECONDS = 5.0
_POLLING_RETRY_MAX_DELAY_SECONDS = 60.0


async def _run_polling_with_retry(dp: Dispatcher, bot: Bot) -> None:
    """Run polling, retrying on network errors with backoff.

    A transient `TelegramNetworkError` (e.g. a blip reaching Telegram) must not
    propagate out of run_bot and tear down the shared TaskGroup (FastAPI/WhatsApp).
    Cancellation propagates for clean shutdown.
    """
    delay = _POLLING_RETRY_DELAY_SECONDS
    while True:
        try:
            await dp.start_polling(bot)
            return
        except TelegramNetworkError:
            logger.warning("Polling stopped with a network error, retrying in %.0fs", delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, _POLLING_RETRY_MAX_DELAY_SECONDS)


async def warn_if_groups_are_hidden(bot: Bot) -> None:
    """With privacy mode on, a bot that is not a group's admin never sees voice notes there."""
    me = await bot.get_me()
    if not me.can_read_all_group_messages:
        logger.warning(
            "Privacy mode is on: in a group the bot sees only commands and replies to it, unless it is an admin "
            "there; turn it off with BotFather's /setprivacy"
        )


async def run_bot() -> None:
    """Initialize bot, register commands, run self-test, and start polling."""
    bot = build_bot()
    register_admin_bot(bot)
    dp = build_dispatcher()
    selftest_task: asyncio.Task[None] | None = None
    try:
        try:
            await setup_bot_commands(bot)
            await warn_if_groups_are_hidden(bot)
        except TelegramNetworkError:
            # Command-menu registration is cosmetic; a startup network blip to Telegram
            # must not crash the whole app (run_bot shares a TaskGroup with FastAPI).
            logger.warning("Could not register bot commands at startup, continuing to polling")
        # Selftest runs as a background task so a hanging provider never blocks polling.
        selftest_task = asyncio.create_task(run_selftest(bot), name="selftest")
        await _run_polling_with_retry(dp, bot)
    finally:
        if selftest_task is not None and not selftest_task.done():
            selftest_task.cancel()
        await bot.session.close()


__all__ = [
    "ADMIN_COMMANDS",
    "BOT_COMMANDS",
    "COMMAND_HANDLERS",
    "BotSenderRejectMiddleware",
    "Message",
    "build_bot",
    "build_dispatcher",
    "build_router",
    "run_bot",
    "setup_bot_commands",
]
