from unittest.mock import AsyncMock

import pytest

from app.api.v1 import conversation
from app.modules.conversation_modes import ConversationMode
from app.schemas.conversation import MessageCreate


@pytest.mark.anyio
async def test_text_conversation_keeps_established_hinglish(monkeypatch):
    user_message = {
        "id": "message-1",
        "role": "user",
        "content": "Yes, that sounds good.",
    }
    assistant_message = {
        "id": "message-2",
        "role": "assistant",
        "content": "Main help karungi.",
    }
    monkeypatch.setattr(
        conversation.conversation_repository,
        "add_message",
        AsyncMock(side_effect=[user_message, assistant_message]),
    )
    monkeypatch.setattr(
        conversation.conversation_repository,
        "get_messages",
        AsyncMock(return_value=(
            [
                {"role": "user", "content": "Please keep speaking Hinglish."},
                {"role": "assistant", "content": "Bilkul, main sun rahi hoon."},
                user_message,
            ],
            3,
        )),
    )
    monkeypatch.setattr(
        conversation,
        "get_consented_memory_context",
        AsyncMock(return_value=""),
    )
    monkeypatch.setattr(
        conversation,
        "generate_reply",
        AsyncMock(return_value="Main samajh gayi."),
    )
    monkeypatch.setattr(
        conversation,
        "schedule_memory_extraction",
        lambda **kwargs: None,
    )

    await conversation.send_message(
        "conversation-1",
        MessageCreate(content=user_message["content"]),
        {"_id": "user-1", "display_name": "Mizu user"},
    )

    conversation.generate_reply.assert_awaited_once()
    assert conversation.generate_reply.await_args.kwargs["response_language"] == (
        "hinglish"
    )
    assert conversation.generate_reply.await_args.kwargs["mode"] == (
        ConversationMode.LISTEN
    )


@pytest.mark.parametrize(
    ("content", "expected_language"),
    [
        ("Mujhe aaj thoda stress ho raha hai.", "hinglish"),
        ("\u092e\u0941\u091d\u0947 \u092c\u093e\u0924 "
         "\u0915\u0930\u0928\u0940 \u0939\u0948", "hi"),
    ],
)
@pytest.mark.anyio
async def test_first_text_turn_uses_detected_response_language(
    monkeypatch,
    content,
    expected_language,
):
    user_message = {"id": "message-1", "role": "user", "content": content}
    assistant_message = {
        "id": "message-2",
        "role": "assistant",
        "content": "Response",
    }
    monkeypatch.setattr(
        conversation.conversation_repository,
        "add_message",
        AsyncMock(side_effect=[user_message, assistant_message]),
    )
    monkeypatch.setattr(
        conversation.conversation_repository,
        "get_messages",
        AsyncMock(return_value=([user_message], 1)),
    )
    monkeypatch.setattr(
        conversation,
        "get_consented_memory_context",
        AsyncMock(return_value=""),
    )
    monkeypatch.setattr(
        conversation,
        "generate_reply",
        AsyncMock(return_value="Response"),
    )
    monkeypatch.setattr(
        conversation,
        "schedule_memory_extraction",
        lambda **kwargs: None,
    )

    await conversation.send_message(
        "conversation-1",
        MessageCreate(content=content),
        {"_id": "user-1"},
    )

    assert conversation.generate_reply.await_args.kwargs["response_language"] == (
        expected_language
    )
