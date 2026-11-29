"""Bounded deterministic LangGraph intake; database owns durable workflow state."""
import re
import unicodedata
from typing import TypedDict
from langgraph.graph import END, START, StateGraph
from .domain import route

CATEGORIES = {"pothole", "road_damage", "water_leak", "waterlogging", "drainage", "sewage", "garbage", "streetlight", "other"}
SUPPORTED_INTAKE_LANGUAGES = ("en", "hi", "kn")
# Written the way a helpful person would ask: one question at a time, everyday
# words, a thank-you before the next question.
PROMPTS = {
    "en": {
        "category": "What problem do you want to tell us about? You can say it in your own words.",
        "description": "Could you tell me a little more? What do you see, and since when?",
        "location": "Thank you. Where is it? Name a road, shop, school or temple nearby.",
        "review": "Thank you, I have written it down. Please check your report and send it.",
    },
    "hi": {
        "category": "आप किस समस्या के बारे में बताना चाहते हैं? अपने शब्दों में बताइए।",
        "description": "क्या आप थोड़ा और बता सकते हैं? आपको क्या दिख रहा है, और यह कब से है?",
        "location": "धन्यवाद। यह कहाँ है? पास की कोई सड़क, दुकान, स्कूल या मंदिर बताइए।",
        "review": "धन्यवाद, मैंने लिख लिया है। कृपया अपनी शिकायत देखिए और भेजिए।",
    },
    "kn": {
        "category": "ನೀವು ಯಾವ ಸಮಸ್ಯೆಯ ಬಗ್ಗೆ ಹೇಳಲು ಬಯಸುತ್ತೀರಿ? ನಿಮ್ಮ ಮಾತಿನಲ್ಲೇ ಹೇಳಿ.",
        "description": "ಇನ್ನೂ ಸ್ವಲ್ಪ ಹೇಳುತ್ತೀರಾ? ನಿಮಗೆ ಏನು ಕಾಣುತ್ತಿದೆ, ಎಷ್ಟು ದಿನದಿಂದ?",
        "location": "ಧನ್ಯವಾದ. ಇದು ಎಲ್ಲಿದೆ? ಹತ್ತಿರದ ರಸ್ತೆ, ಅಂಗಡಿ, ಶಾಲೆ ಅಥವಾ ದೇವಸ್ಥಾನದ ಹೆಸರು ಹೇಳಿ.",
        "review": "ಧನ್ಯವಾದ, ನಾನು ಬರೆದುಕೊಂಡಿದ್ದೇನೆ. ದಯವಿಟ್ಟು ನಿಮ್ಮ ದೂರನ್ನು ಪರಿಶೀಲಿಸಿ ಕಳುಹಿಸಿ.",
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


# Place phrases in a first free-text message ("near the bus stop", "स्कूल के पास",
# "ಶಾಲೆಯ ಹತ್ತಿರ"). The result is only offered back to the citizen as a
# suggestion; it never fills the location without their confirmation.
_EN_PLACE = re.compile(
    r"\b(near|opposite|behind|beside|next to|in front of|outside|at|on|in)\s+(.+?)"
    r"(?=[,.;:!?\n]|\s+(?:and|but|since|for|from|because|which|where|is|are|was|has|have|it|there)\b|$)",
    re.IGNORECASE,
)
_EN_NOT_PLACE = {
    "night", "day", "days", "morning", "evening", "afternoon", "week", "weeks", "month", "months", "year",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "all", "time", "times",
    "least", "once", "last", "this", "that", "two", "three", "four", "five", "many", "some", "front",
}
_HI_PLACE = re.compile(r"((?:\S+\s+)?\S+)\s+(के\s+(?:पास|सामने|पीछे|बगल\s+में|नज़दीक|नजदीक|आगे)|ke\s+(?:paas|pass|pas|samne|saamne|peeche|piche))(?!\S)", re.IGNORECASE)
_KN_PLACE = re.compile(r"((?:\S+\s+)?\S+)\s+(ಹತ್ತಿರ|ಬಳಿ|ಎದುರು|ಮುಂದೆ|ಹಿಂದೆ|ಪಕ್ಕ)(?!\S)")
_ARTICLES = {"the", "a", "an", "our", "my", "your", "their"}


def infer_location(text: str) -> str | None:
    """Return the place phrase a citizen already gave in their own words, or None."""
    cleaned = " ".join(unicodedata.normalize("NFC", text).split())
    found: list[tuple[int, str]] = []
    for match in _EN_PLACE.finditer(cleaned):
        words = match.group(2).split()
        head = next((word.lower() for word in words if word.lower() not in _ARTICLES), "")
        if words and head and head not in _EN_NOT_PLACE and len(words) <= 10 and not head.isdigit():
            found.append((match.start(), f"{match.group(1)} {match.group(2)}"))
            break
    for pattern in (_HI_PLACE, _KN_PLACE):
        match = pattern.search(cleaned)
        if match:
            found.append((match.start(), f"{match.group(1)} {match.group(2)}"))
    if not found:
        return None
    phrase = min(found)[1].strip()
    return phrase[:120] if len(phrase) >= 3 else None


class IntakeState(TypedDict, total=False):
    category: str
    category_inferred: bool
    heard_location: str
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
