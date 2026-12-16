"""Vérifie les textes de `backend/messages.py`."""
from backend import messages

MESSAGES = {
    name: value
    for name, value in vars(messages).items()
    if name.isupper()
}


def test_messages_are_defined():
    assert MESSAGES


def test_each_message_is_a_non_empty_sentence():
    for name, text in MESSAGES.items():
        assert isinstance(text, str), name
        assert text.strip() == text and text.endswith("."), name


def test_two_messages_never_share_the_same_text():
    texts = list(MESSAGES.values())
    assert len(texts) == len(set(texts))
