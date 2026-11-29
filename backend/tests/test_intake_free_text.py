"""Free-text first message: infer the category instead of discarding the sentence."""

from uuid import uuid4

import pytest

from app.intake import CATEGORIES, infer_category
from test_api import auth, client  # noqa: F401  (client is a fixture)


def start(client, email, language="en"):
    user = auth(client, email)
    assert client.post("/api/v1/users/me/consents", headers=user, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}).status_code == 201
    body = client.post("/api/v1/conversations", headers=user, json={"language": language}).json()
    return user, body["id"]


def send(client, user, cid, text):
    revision = client.get(f"/api/v1/conversations/{cid}", headers=user).json()["revision"]
    response = client.post(f"/api/v1/conversations/{cid}/messages", headers={**user, "Idempotency-Key": str(uuid4())}, json={"content": text, "expected_revision": revision})
    assert response.status_code == 200, response.text
    return response.json()["state"]


def test_english_sentence_sets_category_and_description(client):
    user, cid = start(client, "free-en@example.com")
    sentence = "There is a big pothole on MG Road near the bus stop"
    state = send(client, user, cid, sentence)
    assert state["category"] == "pothole"
    assert state["description"] == sentence
    assert state["category_inferred"] is True
    assert state["pending"] == "location"
    final = send(client, user, cid, "MG Road bus stop")
    assert final["pending"] == "review"


@pytest.mark.parametrize("language,text,expected", [
    ("hi", "हमारी गली में बहुत कचरा पड़ा है", "garbage"),
    ("hi", "सड़क पर बड़ा गड्ढा हो गया है", "pothole"),
    ("hi", "gali mein bahut kachra pada hai", "garbage"),
    ("hi", "nali band ho gayi hai aur badbu aa rahi hai", "drainage"),
    ("hi", "raat ko batti nahi jalti hai yahan", "streetlight"),
    ("hi", "pipe se paani leak ho raha hai subah se", "water_leak"),
    ("kn", "ರಸ್ತೆಯಲ್ಲಿ ದೊಡ್ಡ ಗುಂಡಿ ಇದೆ ಅಪಾಯಕಾರಿ", "pothole"),
    ("kn", "ನಮ್ಮ ಬೀದಿಯಲ್ಲಿ ಕಸ ತುಂಬಿದೆ ತುಂಬಾ ದಿನಗಳಿಂದ", "garbage"),
])
def test_hindi_kannada_and_romanized_sentences_infer_category(client, language, text, expected):
    user, cid = start(client, f"free-{uuid4().hex[:8]}@example.com", language)
    state = send(client, user, cid, text)
    assert state["category"] == expected
    assert state["description"] == text
    assert state["category_inferred"] is True
    assert state["pending"] == "location"


def test_short_inferred_word_sets_only_category(client):
    user, cid = start(client, "free-short@example.com")
    state = send(client, user, cid, "kachra")
    assert state["category"] == "garbage"
    assert state["category_inferred"] is True
    assert "description" not in state or not state["description"]
    assert state["pending"] == "description"


def test_unmatched_sentence_is_kept_as_description(client):
    user, cid = start(client, "free-none@example.com")
    sentence = "Something is wrong outside my house since Monday"
    state = send(client, user, cid, sentence)
    assert state["pending"] == "category"
    assert state["description"] == sentence
    assert state.get("category_inferred") is not True
    chosen = send(client, user, cid, "other")
    assert chosen["category"] == "other"
    assert chosen["description"] == sentence
    assert chosen["pending"] == "location"


def test_exact_category_code_still_works(client):
    user, cid = start(client, "free-code@example.com")
    state = send(client, user, cid, "Streetlight")
    assert state["category"] == "streetlight"
    assert state.get("category_inferred") is not True
    assert state["pending"] == "description"


def test_keyword_table_covers_every_specific_category():
    samples = {
        "pothole": ["pothole", "गड्ढा", "gaddha", "ಗುಂಡಿ"],
        "road_damage": ["the road is broken", "टूटी सड़क", "sadak tooti", "ರಸ್ತೆ ಹಾಳಾಗಿದೆ"],
        "water_leak": ["water leak", "पानी का रिसाव", "paani leak", "ನೀರು ಸೋರಿಕೆ"],
        "waterlogging": ["waterlogging after rain", "जलभराव", "paani bhar gaya", "ನೀರು ನಿಂತಿದೆ"],
        "drainage": ["blocked drain", "नाली", "nali", "ಚರಂಡಿ"],
        "sewage": ["sewage overflow", "सीवर", "sewer", "ಒಳಚರಂಡಿ"],
        "garbage": ["garbage", "कचरा", "kachra", "ಕಸ"],
        "streetlight": ["street light", "बत्ती", "batti", "ಬೀದಿ ದೀಪ"],
    }
    assert set(samples) == CATEGORIES - {"other"}
    for category, texts in samples.items():
        for text in texts:
            assert infer_category(text) == category, (text, infer_category(text))
    assert infer_category("hello there") is None
