import pytest

from app.modules.conversation_modes import ConversationMode
from app.services.safety_service import (
    HINDI_SAFETY_RESPONSE,
    HINGLISH_SAFETY_RESPONSE,
    SAFETY_RESPONSE,
    get_safety_response,
)


@pytest.mark.parametrize(
    ("language", "expected_response"),
    [
        ("en", SAFETY_RESPONSE),
        ("hinglish", HINGLISH_SAFETY_RESPONSE),
        ("hi", HINDI_SAFETY_RESPONSE),
    ],
)
def test_crisis_support_uses_the_locked_language(language, expected_response):
    assert get_safety_response(
        ConversationMode.SAFETY_SUPPORT,
        language,
    ) == expected_response


def test_non_safety_mode_does_not_get_crisis_response():
    assert get_safety_response(ConversationMode.LISTEN, "hi") is None
