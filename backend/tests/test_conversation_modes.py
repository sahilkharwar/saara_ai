import pytest

from app.modules.conversation_modes import (
    ConversationMode,
    detect_conversation_mode,
)


@pytest.mark.parametrize(
    ("message", "expected_mode"),
    [
        ("I feel sad today.", ConversationMode.COMFORT),
        ("Tell me a joke, please.", ConversationMode.DISTRACT),
        ("I want to kill myself.", ConversationMode.SAFETY_SUPPORT),
        ("I don't want to live anymore.", ConversationMode.SAFETY_SUPPORT),
        ("Mujhe jeena nahi hai.", ConversationMode.SAFETY_SUPPORT),
    ],
)
def test_conversation_mode_uses_explicit_text_patterns(
    message,
    expected_mode,
):
    assert detect_conversation_mode(message) == expected_mode


def test_empty_transcript_defaults_to_listen():
    assert detect_conversation_mode("  ") == ConversationMode.LISTEN
