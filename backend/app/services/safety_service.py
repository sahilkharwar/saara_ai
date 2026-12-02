from app.modules.conversation_modes import ConversationMode


SAFETY_RESPONSE = (
    "Thank you for trusting me with this. "
    "I want to understand what is happening and help you stay safe. "
    "Are you in immediate danger right now, "
    "or have you taken anything or hurt yourself? "
    "If you may act on these thoughts or are in immediate danger, "
    "please contact local emergency services now or go to the "
    "nearest emergency department. If possible, reach out to "
    "someone you trust and ask them to stay with you."
)


def get_safety_response(
    mode: ConversationMode,
) -> str | None:
    """
    Return a conservative initial safety response.

    This is not a validated crisis assessment system.
    """

    if mode == ConversationMode.SAFETY_SUPPORT:
        return SAFETY_RESPONSE

    return None