"""Core Telegram handlers: start, GPT command conversation, stats, hub routing."""

import logging

from aiogram import Bot
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from evlampiy.localization import translates
from evlampiy.mongo import get_chat_language, get_gpt_command, set_gpt_command
from evlampiy.services.stats_service import build_stats_text
from evlampiy.telegram.chat_params import (
    EventLike,
    ensure_admin,
    ensure_private,
    get_chat_id,
    is_bot_admin_in_private,
    is_user_admin,
)
from evlampiy.telegram.handlers.account import (
    link_whatsapp,
    mystats_command,
    unlink_whatsapp,
)
from evlampiy.telegram.handlers.obsidian import (
    categorize_all,
    connect_github,
    disconnect_github,
    setup_obsidian_git,
    toggle_categorize,
    toggle_obsidian,
)
from evlampiy.telegram.handlers.payments import balance_command, buy_command
from evlampiy.telegram.handlers.settings import (
    hub_show_language_menu,
    hub_show_provider,
    toggle_cleanup,
)

logger = logging.getLogger(__name__)


class GptCommandStates(StatesGroup):
    """FSM states for the /enter_your_command flow."""

    waiting = State()


# Backwards-compatible alias for tests / older code paths
WAITING_FOR_COMMAND = GptCommandStates.waiting


async def start(message: Message, bot: Bot) -> None:
    if not await is_user_admin(message, bot):
        return

    chat_id = get_chat_id(message)
    chat_language = await get_chat_language(chat_id)
    gpt_command = await get_gpt_command(chat_id)
    text_to_send = translates["start_message"][chat_language].format(
        chat_language=chat_language,
        gpt_command=gpt_command,
    )
    await message.answer(text_to_send, parse_mode="HTML")


async def enter_your_command(message: Message, bot: Bot, state: FSMContext) -> None:
    if not await ensure_admin(message, bot):
        return

    await message.answer("Please enter your command for GPT:")
    await state.set_state(GptCommandStates.waiting)


async def handle_command_input(message: Message, bot: Bot, state: FSMContext) -> None:
    text = message.text
    if not text or not await ensure_admin(message, bot):
        await state.clear()
        return
    chat_id = get_chat_id(message)
    await set_gpt_command(chat_id, text)
    await message.answer(f"Your command '{text}' has been saved.")
    await state.clear()


async def enter_your_command_from_hub(callback: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    if not isinstance(callback.message, Message):
        return
    if not await ensure_admin(callback, bot):
        return
    await callback.answer()
    await callback.message.answer("Please enter your command for GPT:")
    await state.set_state(GptCommandStates.waiting)


# ---------------------------------------------------------------------------
# Admin stats
# ---------------------------------------------------------------------------


async def stats_command(message: Message) -> None:
    if not await is_bot_admin_in_private(message):
        return
    text = await build_stats_text()
    await message.answer(text, parse_mode="HTML")


# ---------------------------------------------------------------------------
# Hub callback router — dispatches hub_* callbacks to the correct handler
# ---------------------------------------------------------------------------

_HUB_ACTIONS = {
    "language": hub_show_language_menu,
    "buy": buy_command,
    "balance": balance_command,
    "mystats": mystats_command,
    "toggle_obsidian": toggle_obsidian,
    "toggle_categorize": toggle_categorize,
    "toggle_cleanup": toggle_cleanup,
    "categorize": categorize_all,
    "setup_obsidian_git": setup_obsidian_git,
    "connect_github": connect_github,
    "disconnect_github": disconnect_github,
    "link_whatsapp": link_whatsapp,
    "unlink_whatsapp": unlink_whatsapp,
    "provider": hub_show_provider,
}


# The chat's own settings, which only its admins change; the rest of the hubs are the presser's own.
_CHAT_SETTINGS_ACTIONS = frozenset({"language", "provider"})

# The presser's own settings and account, kept to the private chat, with the text a group press gets.
_PRIVATE_ACTIONS: dict[str, str] = {
    "toggle_obsidian": "set_up_in_private",
    "toggle_categorize": "set_up_in_private",
    "toggle_cleanup": "set_up_in_private",
    "categorize": "set_up_in_private",
    "setup_obsidian_git": "set_up_in_private",
    "connect_github": "set_up_in_private",
    "disconnect_github": "set_up_in_private",
    "buy": "private_chat_only",
    "balance": "private_chat_only",
    "mystats": "private_chat_only",
    "link_whatsapp": "private_chat_only",
    "unlink_whatsapp": "private_chat_only",
}


async def hub_callback_router(callback: CallbackQuery, bot: Bot) -> None:
    if callback.data is None:
        return
    action = callback.data.replace("hub_", "")
    if action in _CHAT_SETTINGS_ACTIONS and not await ensure_admin(callback, bot):
        return
    # A refusal is the press's answer: Telegram takes one, so the checks come before it.
    refusal = _PRIVATE_ACTIONS.get(action)
    if refusal and not await ensure_private(callback, refusal):
        return
    await callback.answer()

    handler = _HUB_ACTIONS.get(action)
    if handler:
        # All hub-action handlers accept (event, bot) where event is Message or CallbackQuery
        event: EventLike = callback
        await handler(event, bot)
