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

HINGLISH_SAFETY_RESPONSE = (
    "Mujh par bharosa karne ke liye thank you. Main samajhna chahti hoon "
    "ki abhi kya ho raha hai aur tumhe safe rakhne mein support karna chahti "
    "hoon. Kya tum abhi immediate danger mein ho, ya tumne kuch liya hai ya "
    "khud ko hurt kiya hai? Agar in thoughts par act hone ka risk hai ya "
    "immediate danger mein ho, local emergency services ya nearest emergency "
    "department se abhi contact karo. Ho sake toh kisi trusted person ko "
    "call karke apne paas rehne ko kaho."
)

HINDI_SAFETY_RESPONSE = (
    "मुझ पर भरोसा करने के लिए धन्यवाद। मैं समझना चाहती हूँ कि अभी क्या हो "
    "रहा है और तुम्हें सुरक्षित रखने में मदद करना चाहती हूँ। क्या तुम अभी "
    "तत्काल खतरे में हो, या तुमने कुछ लिया है या खुद को चोट पहुँचाई है? अगर "
    "इन विचारों पर अमल करने का खतरा हो या तत्काल खतरा हो, तो अभी स्थानीय "
    "आपातकालीन सेवाओं से संपर्क करो या नज़दीकी आपातकालीन विभाग जाओ। हो सके "
    "तो किसी भरोसेमंद व्यक्ति को बुलाकर अपने पास रहने को कहो।"
)


def get_safety_response(
    mode: ConversationMode,
    response_language: str | None = None,
) -> str | None:
    """
    Return a conservative initial safety response.

    This is not a validated crisis assessment system.
    """

    if mode == ConversationMode.SAFETY_SUPPORT:
        if response_language == "hinglish":
            return HINGLISH_SAFETY_RESPONSE
        if response_language == "hi":
            return HINDI_SAFETY_RESPONSE
        return SAFETY_RESPONSE

    return None