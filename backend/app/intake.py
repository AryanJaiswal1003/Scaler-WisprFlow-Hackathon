"""Bounded deterministic LangGraph intake; database owns durable workflow state."""
import re
import unicodedata
from typing import TypedDict
from langgraph.graph import END, START, StateGraph
from .domain import route

CATEGORIES = {"pothole", "road_damage", "water_leak", "waterlogging", "drainage", "sewage", "garbage", "streetlight", "other"}
SUPPORTED_INTAKE_LANGUAGES = ("en", "hi", "kn")
PROMPTS = {
    "en": {
        "category": "Choose a category from the options.",
        "description": "Please describe the issue in at least 10 characters.",
        "location": "Where is the issue? Please give a location or landmark.",
        "review": "Review the draft, edit it if needed, then confirm before submission.",
    },
    "hi": {
        "category": "विकल्पों में से श्रेणी चुनें।",
        "description": "कृपया समस्या कम से कम 10 अक्षरों में बताएं।",
        "location": "समस्या कहाँ है? कृपया स्थान या पहचान बताएं।",
        "review": "ड्राफ्ट देखें, जरूरत हो तो बदलें, फिर जमा करने से पहले पुष्टि करें।",
    },
    "kn": {
        "category": "ಆಯ್ಕೆಗಳಿಂದ ವರ್ಗವನ್ನು ಆರಿಸಿ.",
        "description": "ದಯವಿಟ್ಟು ಸಮಸ್ಯೆಯನ್ನು ಕನಿಷ್ಠ 10 ಅಕ್ಷರಗಳಲ್ಲಿ ವಿವರಿಸಿ.",
        "location": "ಸಮಸ್ಯೆ ಎಲ್ಲಿದೆ? ದಯವಿಟ್ಟು ಸ್ಥಳ ಅಥವಾ ಗುರುತು ನೀಡಿ.",
        "review": "ಕರಡು ಪರಿಶೀಲಿಸಿ, ಬೇಕಾದರೆ ತಿದ್ದುಪಡಿ ಮಾಡಿ, ನಂತರ ಸಲ್ಲಿಸುವ ಮೊದಲು ದೃಢೀಕರಿಸಿ.",
    },
}

# Deterministic keyword table for inferring a category from a citizen's first
# free-text message. English, Hindi (Devanagari and common romanized words) and
# Kannada. Matching is a suggestion only: the citizen reviews and can edit the
# category on the draft before confirming it. "other" has no keywords.
CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "pothole": (
        "pothole", "potholes", "pot hole", "pot holes", "crater",
        "गड्ढा", "गड्ढे", "गड्डा", "गड्डे", "खड्डा", "खड्डे",
        "gaddha", "gaddhe", "gadda", "gadde", "khadda", "khadde",
        "ಗುಂಡಿ", "ಗುಂಡಿಗಳು", "ಹೊಂಡ", "gundi",
    ),
    "road_damage": (
        "road damage", "damaged road", "road is damaged", "broken road", "road is broken", "road broken",
        "cracked road", "road crack", "cracks in the road", "uneven road", "broken footpath", "footpath is broken",
        "broken pavement", "road caved", "road cave in", "road sinking",
        "टूटी सड़क", "सड़क टूटी", "सड़क खराब", "खराब सड़क", "सड़क धंस", "फुटपाथ टूटा",
        "sadak tooti", "tooti sadak", "sadak tuti", "tuti sadak", "sadak kharab", "kharab sadak", "rasta kharab", "toota rasta",
        "ರಸ್ತೆ ಹಾಳಾಗಿದೆ", "ಹಾಳಾದ ರಸ್ತೆ", "ರಸ್ತೆ ಬಿರುಕು", "ರಸ್ತೆ ಕುಸಿದಿದೆ", "raste halagide",
    ),
    "water_leak": (
        "water leak", "water leaking", "leaking water", "leaking pipe", "pipe leak", "pipeline leak", "leakage",
        "pipe burst", "burst pipe", "water wastage", "leaking",
        "पानी का रिसाव", "रिसाव", "पाइप फटा", "पाइप फट", "पानी लीक", "पानी बह रहा",
        "paani leak", "pani leak", "pipe leak", "pipe phat", "paani beh", "pani beh", "risav",
        "ನೀರು ಸೋರಿಕೆ", "ಸೋರಿಕೆ", "ಪೈಪ್ ಒಡೆದಿದೆ", "ಪೈಪ್ ಒಡೆದು", "neeru sorike",
    ),
    "waterlogging": (
        "waterlogging", "waterlogged", "water logging", "water logged", "flooded", "flooding", "flood",
        "stagnant water", "standing water", "water accumulated", "water accumulation",
        "जलभराव", "जल भराव", "पानी भरा", "पानी भर", "पानी जमा",
        "jalbharav", "jal bharav", "paani bhar", "pani bhar", "paani jama", "pani jama",
        "ನೀರು ನಿಂತಿದೆ", "ಜಲಾವೃತ", "ನೀರು ತುಂಬಿದೆ", "ನೀರು ನಿಂತು",
    ),
    "drainage": (
        "drain", "drains", "drainage", "blocked drain", "clogged drain", "storm drain", "gutter", "nullah",
        "नाली", "नाला", "नालियां", "जल निकासी",
        "nali", "naali", "nala", "naala",
        "ಚರಂಡಿ", "ಮೋರಿ", "charandi",
    ),
    "sewage": (
        "sewage", "sewer", "sewers", "sewerage", "manhole", "septic", "sewage overflow",
        "सीवर", "सीवेज", "गटर", "मैनहोल",
        "seewar", "sewar", "gatar", "manhol",
        "ಒಳಚರಂಡಿ", "ಮ್ಯಾನ್‌ಹೋಲ್", "ಮ್ಯಾನ್ ಹೋಲ್", "ಕೊಳಚೆ", "olacharandi",
    ),
    "garbage": (
        "garbage", "trash", "rubbish", "litter", "waste", "dumping", "dumped", "debris", "refuse", "garbage dump",
        "कचरा", "कूड़ा", "कुड़ा", "कूड़े", "गंदगी",
        "kachra", "kachara", "kooda", "kuda", "koodaa", "gandagi", "gandgi",
        "ಕಸ", "ಕಸದ", "ತ್ಯಾಜ್ಯ", "kasa",
    ),
    "streetlight": (
        "streetlight", "streetlights", "street light", "street lights", "street lamp", "street lamps", "lamp post",
        "lamppost", "light pole", "light not working", "lights not working", "lights are off", "no light",
        "स्ट्रीट लाइट", "स्ट्रीटलाइट", "बत्ती", "बत्तियां", "बिजली का खंभा", "लाइट नहीं",
        "batti", "battiyan", "street lite", "light nahi", "khamba",
        "ಬೀದಿ ದೀಪ", "ಬೀದಿದೀಪ", "ದೀಪ", "ಲೈಟ್", "beedi deepa",
    ),
}
_ASCII_WORD = re.compile(r"[a-z]")


def _normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).lower().split())


def _matches(text: str, keyword: str) -> bool:
    if keyword.isascii():
        # Whole-word match for Latin script so "light" does not match "highlight".
        return re.search(r"(?<![a-z])" + re.escape(keyword) + r"(?![a-z])", text) is not None
    # Devanagari and Kannada words inflect with attached suffixes; match substrings.
    return keyword in text


def infer_category(text: str) -> str | None:
    """Return the best keyword-matched category for free text, or None."""
    normalized = _normalize(text)
    if not normalized:
        return None
    best, best_score = None, 0
    for category, keywords in CATEGORY_KEYWORDS.items():
        score = sum(len(keyword) for keyword in keywords if _matches(normalized, _normalize(keyword)))
        if score > best_score:
            best, best_score = category, score
    return best


class IntakeState(TypedDict, total=False):
    category: str
    category_inferred: bool
    description: str
    location: str
    language: str
    pending: str
    question: str
    routing: list[dict]

def prompt(state: IntakeState, key: str) -> str:
    language = state.get("language", "en")
    prompts = PROMPTS[language] if language in PROMPTS else PROMPTS["en"]
    return prompts[key]

def validate(state: IntakeState):
    if state.get("category", "") not in CATEGORIES:
        return {"pending": "category", "question": prompt(state, "category")}
    if len(state.get("description", "").strip()) < 10:
        return {"pending": "description", "question": prompt(state, "description")}
    if len(state.get("location", "").strip()) < 3:
        return {"pending": "location", "question": prompt(state, "location")}
    return {"pending": "review", "question": prompt(state, "review")}

def direction(state: IntakeState):
    return "routing" if state["pending"] == "review" else END

def routing(state: IntakeState):
    return {"routing": route(state["category"], state["description"])}

builder = StateGraph(IntakeState)
builder.add_node("validate", validate)
builder.add_node("routing", routing)
builder.add_edge(START, "validate")
builder.add_conditional_edges("validate", direction, {"routing": "routing", END: END})
builder.add_edge("routing", END)
graph = builder.compile()

def advance(state: dict) -> dict:
    return graph.invoke(state, {"recursion_limit": 8})
