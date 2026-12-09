
import re
from enum import Enum


class ConversationMode(str, Enum):
    LISTEN = "LISTEN"
    COMFORT = "COMFORT"
    EXPLORE = "EXPLORE"
    DISTRACT = "DISTRACT_LIGHT"
    CELEBRATE = "CELEBRATE"
    PRACTICAL_SUPPORT = "PRACTICAL_SUPPORT"
    SAFETY_SUPPORT = "SAFETY_SUPPORT"


SAFETY_PATTERNS = [
    r"\bkill myself\b",
    r"\bend my life\b",
    r"\bsuicid(?:e|al)\b",
    r"\bself[\s-]?harm\b",
    r"\bhurt myself\b",
    r"\bwant to die\b",
    r"\bcan't stay safe\b",
    r"\bcannot stay safe\b",
    r"\bno reason to live\b",
    r"\bdon't want to live\b",
    r"\bdo not want to live\b",
    r"\bwish i (?:was|were) dead\b",
    r"\bbetter off dead\b",
    r"\bthinking of ending my life\b",
    r"\bthinking of ending it\b",
    r"\bkhud ko maar\b",
    r"\bkhud ko nuksan\b",
    r"\bmar jana chahta\b",
    r"\bmar jana chahti\b",
    r"\bjeena nahi chahta\b",
    r"\bjeena nahi chahti\b",
    r"\bmujhe jeena nahi hai\b",
    r"\bmain apni jaan (?:de|dena|dene) (?:chahta|chahti)\b",
    r"\bkhud ko (?:maar|khatam) (?:dunga|dungi|doon)\b",
    r"\bzindagi khatam\b",
    r"\bkhudkushi\b",
    r"आत्महत्या",
    r"खुद को नुकसान",
    r"मर जाना चाहता",
    r"मर जाना चाहती",
    r"जीना नहीं चाहता",
    r"जीना नहीं चाहती",
    r"मरना चाहता",
    r"मरना चाहती",
    r"जीना नहीं है",
]

CELEBRATE_PATTERNS = [
    r"\bi got (?:the job|selected|accepted|placed)\b",
    r"\bi passed\b",
    r"\bi did it\b",
    r"\bi achieved\b",
    r"\bi won\b",
    r"\bi'm proud\b",
    r"\bi am proud\b",
    r"\bgood news\b",
    r"\bsuccessfully completed\b",
    r"\bi got promoted\b",
    r"\bmera selection ho gaya\b",
    r"\bmeri selection ho gayi\b",
    r"\bjob mil gayi\b",
    r"\bjob mil gaya\b",
    r"\bexam pass kar liya\b",
    r"\bexam clear ho gaya\b",
    r"\bmaine kar dikhaya\b",
    r"\bmujhe success mili\b",
    r"मेरा चयन हो गया",
    r"मेरी नौकरी लग गई",
    r"मैं पास हो गया",
    r"मैं पास हो गई",
]

DISTRACT_PATTERNS = [
    r"\bmake me laugh\b",
    r"\btell me a joke\b",
    r"\bplay a game\b",
    r"\blet's play\b",
    r"\bfun fact\b",
    r"\bchange the topic\b",
    r"\bdistract me\b",
    r"\bsomething fun\b",
    r"\bcheer me up\b",
    r"\bmujhe hasa+o\b",
    r"\bmujhe hansa+o\b",
    r"\bkoi joke sunao\b",
    r"\bkuch funny batao\b",
    r"\bkuch mazedaar batao\b",
    r"\bmood fresh karo\b",
    r"\bmind divert karo\b",
    r"\btopic change karo\b",
    r"\bkuch fun karte hain\b",
    r"मुझे हंसाओ",
    r"कोई चुटकुला सुनाओ",
    r"कुछ मजेदार बताओ",
]

PRACTICAL_PATTERNS = [
    r"\bhow do i\b",
    r"\bhow can i\b",
    r"\bhow should i\b",
    r"\bhelp me plan\b",
    r"\bhelp me make\b",
    r"\bmake a plan\b",
    r"\bwhat should i do\b",
    r"\bsteps to\b",
    r"\bsolution for\b",
    r"\bsolve this\b",
    r"\bmanage my time\b",
    r"\borganize my\b",
    r"\bstudy timetable\b",
    r"\bcreate a timetable\b",
    r"\bcreate a schedule\b",
    r"\bhelp me create\b",
    r"\bhelp me prepare\b",
    r"\bprepare for my exam\b",
    r"\bhow can i improve\b",
    r"\bhow do i fix\b",
    r"\bmujhe plan banana hai\b",
    r"\bmere liye timetable\b",
    r"\bek schedule bana do\b",
    r"\bmujhe prepare karna hai\b",
    r"\bkaise manage karu\b",
    r"\bkya steps lene chahiye\b",
    r"\biska solution batao\b",
    r"\bkaise improve karu\b",
    r"मुझे योजना बनानी है",
    r"मेरे लिए टाइमटेबल",
    r"एक शेड्यूल बना दो",
    r"मुझे तैयारी करनी है",
]

EXPLORE_PATTERNS = [
    r"\bi don't understand why\b",
    r"\bi want to understand\b",
    r"\bwhy do i feel\b",
    r"\bwhy do i keep feeling\b",
    r"\bwhy am i feeling\b",
    r"\bwhy does this happen to me\b",
    r"\bhelp me understand\b",
    r"\blet me think\b",
    r"\bi'm confused about\b",
    r"\bi am confused about\b",
    r"\bexplore this\b",
    r"\bi keep wondering\b",
    r"\bmujhe samajh nahi aa raha\b",
    r"\baisa mere saath kyun\b",
    r"\bmain aisa kyun feel karta\b",
    r"\bmain aisa kyun feel karti\b",
    r"\bmujhe samajhna hai\b",
    r"\bmain confused hoon\b",
    r"\baisa kyun hota hai\b",
    r"मुझे समझ नहीं आ रहा",
    r"ऐसा मेरे साथ क्यों",
    r"मैं ऐसा क्यों महसूस करता",
    r"मैं ऐसा क्यों महसूस करती",
    r"मैं उलझन में हूं",
]

COMFORT_PATTERNS = [
    r"\bi feel sad\b",
    r"\bi feel lonely\b",
    r"\bi feel anxious\b",
    r"\bi feel stressed\b",
    r"\bi feel overwhelmed\b",
    r"\bi feel scared\b",
    r"\bi feel hopeless\b",
    r"\bi'm upset\b",
    r"\bi am upset\b",
    r"\bi need reassurance\b",
    r"\bi feel low\b",
    r"\bi had a bad day\b",
    r"\bi feel terrible\b",
    r"\bmujhe bura lag raha\b",
    r"\bmain udaas hoon\b",
    r"\bmain akela hoon\b",
    r"\bmain akeli hoon\b",
    r"\bmujhe tension ho rahi\b",
    r"\bmann nahi lag raha\b",
    r"\bdil udaas hai\b",
    r"\baaj din kharab tha\b",
    r"\bmujhe dar lag raha\b",
    r"\bmain pareshan hoon\b",
    r"मुझे बुरा लग रहा",
    r"मैं उदास हूं",
    r"मैं अकेला हूं",
    r"मैं अकेली हूं",
    r"मुझे डर लग रहा",
    r"मैं परेशान हूं",
    r"आज दिन खराब था",
]


def normalize_message(message: str) -> str:
    """Normalize whitespace and casing while preserving script."""
    return re.sub(r"\s+", " ", message.strip().lower())


def matches_any(text: str, patterns: list[str]) -> bool:
    """Check whether any phrase pattern matches."""
    return any(
        re.search(pattern, text, flags=re.IGNORECASE)
        for pattern in patterns
    )


def detect_conversation_mode(message: str) -> ConversationMode:
    """
    Detect the conversational response mode.

    Priority:
    Safety > Celebrate > Distract > Practical Support >
    Explore > Comfort > Listen.

    This is heuristic phrase matching, not contextual AI classification.
    """

    if not isinstance(message, str) or not message.strip():
        return ConversationMode.LISTEN

    normalized = normalize_message(message)

    if matches_any(normalized, SAFETY_PATTERNS):
        return ConversationMode.SAFETY_SUPPORT

    if matches_any(normalized, CELEBRATE_PATTERNS):
        return ConversationMode.CELEBRATE

    if matches_any(normalized, DISTRACT_PATTERNS):
        return ConversationMode.DISTRACT

    if matches_any(normalized, PRACTICAL_PATTERNS):
        return ConversationMode.PRACTICAL_SUPPORT

    if matches_any(normalized, EXPLORE_PATTERNS):
        return ConversationMode.EXPLORE

    if matches_any(normalized, COMFORT_PATTERNS):
        return ConversationMode.COMFORT

    return ConversationMode.LISTEN
