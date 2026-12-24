"""An update a handler failed on: a record with its traceback, and a short answer to the user."""

import logging

from aiogram import Bot
from aiogram.types import ErrorEvent, Update

from evlampiy.config import settings
from evlampiy.localization import translates
from evlampiy.mongo import get_chat_language
from evlampiy.telegram.chat_params import get_chat_id

logger = logging.getLogger(__name__)


async def on_update_error(event: ErrorEvent, bot: Bot) -> bool:
    """Record the failure, then tell the user something went wrong; the update counts as handled."""
    update = event.update
    logger.error("Update failed: update_id=%s, kind=%s", update.update_id, update.event_type, exc_info=event.exception)
    try:
        await _tell_user(update, bot)
    except Exception:
        # The answer is a courtesy: when it fails too, the record above already says why.
        logger.warning("Could not answer the failed update %s", update.update_id, exc_info=True)
    return True


async def _tell_user(update: Update, bot: Bot) -> None:
    if update.message is not None:
        text = await _text(get_chat_id(update.message))
        await bot.send_message(
            chat_id=update.message.chat.id, text=text, message_thread_id=update.message.message_thread_id
        )
    elif update.callback_query is not None:
        await update.callback_query.answer(await _text(get_chat_id(update.callback_query)), show_alert=True)


async def _text(chat_id: str) -> str:
    try:
        language = await get_chat_language(chat_id)
    except Exception:
        # The database may be what failed; the answer still goes out, in the default language.
        logger.warning("No language for chat %s, answering in the default one", chat_id, exc_info=True)
        language = settings.default_language
    return translates["something_went_wrong"].get(language, translates["something_went_wrong"]["en"])
