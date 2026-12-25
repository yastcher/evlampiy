import enum
import logging
import typing

from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, Chat, Message, User

from evlampiy import const
from evlampiy.config import ENGLISH, LANGUAGES
from evlampiy.credits import is_admin_user, is_blocked_user
from evlampiy.localization import translates
from evlampiy.mongo import get_chat_language
from evlampiy.types import Language

logger = logging.getLogger(__name__)

EventLike = Message | CallbackQuery


class AdminCheck(enum.Enum):
    """Whether the sender may change the chat's settings (ADR-004)."""

    ADMIN = enum.auto()
    NOT_ADMIN = enum.auto()
    UNKNOWN = enum.auto()  # Telegram did not say


def _event_user(event: EventLike) -> User | None:
    return event.from_user


def _event_chat(event: EventLike) -> Chat | None:
    if isinstance(event, Message):
        return event.chat
    if event.message is not None:
        return event.message.chat
    return None


def is_bot_sender(event: EventLike) -> bool:
    """Return True if the event was sent by a Telegram bot account."""
    user = _event_user(event)
    return user is not None and user.is_bot


def is_private_chat(event: EventLike) -> bool:
    chat = _event_chat(event)
    if chat is None:
        return False
    return chat.type == const.PRIVATE_CHAT_TYPE


def language_from_telegram(language_code: str | None) -> Language | None:
    """The bot's language for a Telegram `language_code` by its primary subtag, English for one it lacks (ADR-006)."""
    if not language_code:
        return None
    primary = language_code.split("-")[0].lower()
    return primary if primary in LANGUAGES else ENGLISH


def get_chat_id(event: EventLike) -> str:
    chat = _event_chat(event)
    user = _event_user(event)
    if chat is None or user is None:
        raise ValueError("get_chat_id requires chat and user on the event")
    if is_private_chat(event):
        return f"{const.CHAT_PREFIX_USER}{user.id}"
    return f"{const.CHAT_PREFIX_GROUP}{chat.id}"


async def is_blocked_sender(event: EventLike) -> bool:
    """Whether the user behind `event` is blocked; a post with no user behind it is not."""
    user = _event_user(event)
    return user is not None and await is_blocked_user(str(user.id))


def is_sent_as_the_chat(event: EventLike) -> bool:
    """A message an anonymous admin sent on behalf of its group: only admins can."""
    return isinstance(event, Message) and event.sender_chat is not None and event.sender_chat.id == event.chat.id


async def check_admin(event: EventLike, bot: Bot) -> AdminCheck:
    chat = _event_chat(event)
    user = _event_user(event)
    if chat is None or user is None:
        return AdminCheck.NOT_ADMIN
    if is_private_chat(event) or is_sent_as_the_chat(event):
        return AdminCheck.ADMIN
    try:
        chat_member = await bot.get_chat_member(chat_id=chat.id, user_id=user.id)
    except TelegramAPIError as error:
        logger.warning("Telegram did not say whether user %s is an admin of chat %s: %s", user.id, chat.id, error)
        return AdminCheck.UNKNOWN
    if chat_member.status in (ChatMemberStatus.CREATOR, ChatMemberStatus.ADMINISTRATOR):
        return AdminCheck.ADMIN
    return AdminCheck.NOT_ADMIN


async def is_user_admin(event: EventLike, bot: Bot) -> bool:
    return await check_admin(event, bot) is AdminCheck.ADMIN


def _refused_action(event: EventLike) -> str:
    """The button or command for the log, quoted against forged lines; never the text a user typed (D7)."""
    if isinstance(event, CallbackQuery):
        return repr(event.data)
    words = (event.text or "").split(maxsplit=1)
    return repr(words[0]) if words and words[0].startswith("/") else "a text message"


async def _refuse(event: EventLike, key: str, reason: str) -> None:
    """Log a refusal and answer it in the chat's language: a message, or an alert for a button."""
    what = _refused_action(event)
    chat = _event_chat(event)
    logger.info("Refused %s in chat %s: %s", what, chat.id if chat else None, reason)
    language = await get_chat_language(get_chat_id(event))
    text = translates[key].get(language, translates[key]["en"])
    if isinstance(event, CallbackQuery):
        await event.answer(text, show_alert=True)
    else:
        await event.answer(text)


async def ensure_admin(event: EventLike, bot: Bot) -> bool:
    """True for an admin; anyone else is told why not, and the refusal is logged (ADR-004)."""
    check = await check_admin(event, bot)
    if check is AdminCheck.ADMIN:
        return True
    await _refuse(event, "admin_check_failed" if check is AdminCheck.UNKNOWN else "group_admins_only", check.name)
    return False


async def ensure_private(event: EventLike, key: str = "set_up_in_private") -> bool:
    """True in a private chat; in a group the speaker is pointed there, cleanup and the vault by default (ADR-004)."""
    if is_private_chat(event):
        return True
    await _refuse(event, key, "the speaker's own")
    return False


async def is_bot_admin_in_private(event: EventLike) -> bool:
    """True for the bot's admin in a private chat; in a group the admin is sent there, anyone else gets nothing."""
    user = _event_user(event)
    if user is None or not is_admin_user(str(user.id)):
        return False
    if is_private_chat(event):
        return True
    await _refuse(event, "private_chat_only", "a bot admin command in a group")
    return False


async def reply_text(event: EventLike, text: str, **kwargs: typing.Any) -> None:
    """Reply via callback query message or regular message."""
    if isinstance(event, CallbackQuery):
        msg = event.message
        if not isinstance(msg, Message):  # pragma: no cover
            return
        await msg.answer(text, **kwargs)
    else:
        await event.answer(text, **kwargs)
