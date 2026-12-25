"""The APIs a scenario fakes at their edge: Telegram's Bot API, Wit's SDK client, Groq's HTTP API."""

import dataclasses
import types
import typing
from collections.abc import AsyncIterator

import httpx
import requests
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.methods import (
    AnswerCallbackQuery,
    EditMessageText,
    GetChatMember,
    GetFile,
    SendMessage,
    TelegramMethod,
)
from aiogram.types import ChatMemberMember, ChatMemberOwner, File, InlineKeyboardMarkup, User
from wit.wit import WitError

from evlampiy.config import LANGUAGES


class FakeWit:
    """Wit, an app per language: hears one phrase or fails the way the scenario says; keeps each request's language."""

    def __init__(self) -> None:
        self.heard = ""
        self.failure: str | None = None
        self.fails_from = 1  # the first request that fails, counted from 1
        self.asked_in: list[str] = []

    @property
    def requests(self) -> int:
        return len(self.asked_in)

    def apps(self) -> dict[str, FakeWitApp]:
        """The SDK clients `wit_client.voice_translators` holds, one per language."""
        return {language: FakeWitApp(self, language) for language in LANGUAGES}

    def answer(self) -> dict[str, str]:
        if self.requests < self.fails_from:
            return {"text": self.heard}
        match self.failure:
            case None:
                return {"text": self.heard}
            case "a server error":
                raise WitError("Wit responded with status: 500 (Internal Server Error)")
            case "a network error":
                raise requests.ConnectionError("connection refused")
            case unknown:
                raise AssertionError(f"no such Wit failure in the steps: {unknown}")


@dataclasses.dataclass
class FakeWitApp:
    """One language's SDK client: its request reaches Wit under its language."""

    wit: FakeWit
    language: str

    def speech(self, *_args: object, **_kwargs: object) -> dict[str, str]:
        self.wit.asked_in.append(self.language)
        return self.wit.answer()


class FakeGroq:
    """Groq's HTTP API: hears one phrase or fails the way the scenario says, and keeps requests."""

    def __init__(self) -> None:
        self.heard = ""
        self.failure: str | None = None
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        match self.failure:
            case None:
                return httpx.Response(200, text=self.heard)
            case "a rate limit":
                return httpx.Response(
                    429, headers={"retry-after": "7"}, json={"error": {"code": "rate_limit_exceeded"}}
                )
            case "a server error":
                return httpx.Response(500, text="Internal Server Error")
            case "a timeout":
                raise httpx.ReadTimeout("read timed out", request=request)
            case "a network error":
                raise httpx.ConnectError("connection refused", request=request)
            case unknown:
                raise AssertionError(f"no such Groq failure in the steps: {unknown}")

    def httpx_for_client(self) -> types.SimpleNamespace:
        """`httpx` as `groq_client` sees it: real errors, a client that talks to this fake."""

        def client(**kwargs: typing.Any) -> httpx.AsyncClient:
            return httpx.AsyncClient(transport=httpx.MockTransport(self.handle), **kwargs)

        return types.SimpleNamespace(
            AsyncClient=client, HTTPStatusError=httpx.HTTPStatusError, RequestError=httpx.RequestError
        )


@dataclasses.dataclass
class FakeTelegram:
    """The Bot API: records every call and answers the ones the bot reads."""

    calls: list[TelegramMethod[typing.Any]] = dataclasses.field(default_factory=list)
    fails_to_hand_over_files: bool = False
    member_status: str = "member"
    answered_presses: set[str] = dataclasses.field(default_factory=set)

    async def make_request(
        self, _bot: Bot, method: TelegramMethod[typing.Any], timeout: int | None = None
    ) -> typing.Any:
        del timeout
        if isinstance(method, AnswerCallbackQuery):
            # Telegram takes one answer per press: the second one is rejected and never shown.
            if method.callback_query_id in self.answered_presses:
                raise TelegramBadRequest(method=method, message="Bad Request: query ID is invalid")
            self.answered_presses.add(method.callback_query_id)
        self.calls.append(method)
        if isinstance(method, GetFile):
            if self.fails_to_hand_over_files:
                raise TelegramNetworkError(method=method, message="connection reset")
            return File(file_id=method.file_id, file_unique_id="voice-unique", file_path="voice/1.oga")
        if isinstance(method, GetChatMember):
            return self._member(method)
        return True

    def _member(self, method: GetChatMember) -> ChatMemberOwner | ChatMemberMember:
        user = User(id=method.user_id, is_bot=False, first_name="Speaker")
        match self.member_status:
            case "creator":
                return ChatMemberOwner(user=user, is_anonymous=False)
            case "member":
                return ChatMemberMember(user=user)
            case _:
                raise TelegramBadRequest(method=method, message="Bad Request: member list is inaccessible")

    async def stream_content(self, *_args: object, **_kwargs: object) -> AsyncIterator[bytes]:
        yield b"voice"

    @property
    def replies(self) -> list[str]:
        return [call.text for call in self.calls if isinstance(call, SendMessage)]

    @property
    def edits(self) -> list[str | None]:
        return [call.text for call in self.calls if isinstance(call, EditMessageText)]

    @property
    def alerts(self) -> list[str | None]:
        return [call.text for call in self.calls if isinstance(call, AnswerCallbackQuery) and call.show_alert]

    @property
    def buttons(self) -> list[str | None]:
        return [
            button.callback_data
            for call in self.calls
            if isinstance(call, SendMessage) and isinstance(call.reply_markup, InlineKeyboardMarkup)
            for row in call.reply_markup.inline_keyboard
            for button in row
        ]
