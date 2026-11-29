"""Bounded deterministic LangGraph intake; database owns durable workflow state."""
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

class IntakeState(TypedDict, total=False):
    category: str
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
