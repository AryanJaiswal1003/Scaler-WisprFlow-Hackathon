"""A person who already said where the problem is should not be asked again from scratch.

The place heard in the first sentence is offered back as a suggestion; the
citizen still confirms it (or types another place) before it is used.
"""

import pytest

from app.intake import infer_location
from test_api import client  # noqa: F401  (client is a fixture)
from test_intake_free_text import send, start


@pytest.mark.parametrize("text,expected", [
    ("Big pothole near the MG Road bus stop, two bikes fell last week", "near the MG Road bus stop"),
    ("There is a big pothole on MG Road near the bus stop", "on MG Road near the bus stop"),
    ("Garbage dumped opposite Ganesh temple.", "opposite Ganesh temple"),
    ("Garbage not collected in our lane since Monday", "in our lane"),
    ("स्कूल के पास नाली बंद है", "स्कूल के पास"),
    ("bus stand ke paas kachra pada hai", "bus stand ke paas"),
    ("ಬಸ್ ನಿಲ್ದಾಣದ ಹತ್ತಿರ ದೊಡ್ಡ ಗುಂಡಿ ಇದೆ", "ಬಸ್ ನಿಲ್ದಾಣದ ಹತ್ತಿರ"),
])
def test_place_words_are_heard(text, expected):
    assert infer_location(text) == expected


@pytest.mark.parametrize("text", [
    "Street light not working for a week",
    "The lights are off at night",
    "Water is leaking in the morning and evening",
    "hello there",
    "",
])
def test_times_and_plain_sentences_are_not_places(text):
    assert infer_location(text) is None


def test_first_sentence_offers_the_heard_place_and_yes_uses_it(client):
    user, cid = start(client, "heard-place@example.com")
    state = send(client, user, cid, "Big pothole near the MG Road bus stop, two bikes fell last week")
    assert state["pending"] == "location"
    assert state["heard_location"] == "near the MG Road bus stop"
    assert client.get(f"/api/v1/conversations/{cid}", headers=user).json()["state"]["heard_location"] == "near the MG Road bus stop"
    final = send(client, user, cid, "near the MG Road bus stop")
    assert final["pending"] == "review"
    assert final["location"] == "near the MG Road bus stop"
    assert "heard_location" not in final


def test_no_place_in_the_sentence_means_no_suggestion(client):
    user, cid = start(client, "heard-none@example.com")
    state = send(client, user, cid, "Street light not working for a week")
    assert state["pending"] == "location"
    assert "heard_location" not in state


def test_place_said_while_describing_is_heard_too(client):
    user, cid = start(client, "heard-describe@example.com")
    assert send(client, user, cid, "kachra")["pending"] == "description"
    state = send(client, user, cid, "Garbage is piled up opposite the primary school")
    assert state["pending"] == "location"
    assert state["heard_location"] == "opposite the primary school"
