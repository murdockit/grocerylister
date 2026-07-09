import time

from app.security import make_draft_token, read_draft_token


def test_round_trip_returns_same_draft_id():
    token = make_draft_token(42)
    assert read_draft_token(token, max_age_seconds=3600) == 42


def test_tampered_token_is_rejected():
    token = make_draft_token(42)
    tampered = token[:-1] + ("a" if token[-1] != "a" else "b")
    assert read_draft_token(tampered, max_age_seconds=3600) is None


def test_expired_token_is_rejected():
    token = make_draft_token(42)
    time.sleep(2)
    assert read_draft_token(token, max_age_seconds=1) is None


def test_garbage_token_is_rejected():
    assert read_draft_token("not-a-real-token", max_age_seconds=3600) is None
