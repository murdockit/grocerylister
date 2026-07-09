import datetime as dt

import httpx
import pytest
import respx

from app.config import Settings
from app.kroger import KrogerAuthError, KrogerClient
from app.kroger import InMemoryTokenStore


def _settings() -> Settings:
    return Settings(
        kroger_client_id="test-client-id",
        kroger_client_secret="test-client-secret",
        kroger_redirect_uri="http://localhost:8080/auth/kroger/callback",
    )


@respx.mock
def test_refresh_persists_rotated_refresh_token_before_returning():
    settings = _settings()
    store = InMemoryTokenStore()
    store.save(
        "kroger",
        access_token="old-access-token",
        refresh_token="old-refresh-token",
        expires_at=dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1),
        scope="cart.basic:write",
    )

    respx.post("https://api.kroger.com/v1/connect/oauth2/token").mock(
        return_value=httpx.Response(200, json={
            "access_token": "new-access-token",
            "refresh_token": "new-rotated-refresh-token",
            "expires_in": 1800,
            "token_type": "bearer",
        })
    )

    client = KrogerClient(settings, token_store=store)
    access_token = client.refresh_user_token()

    assert access_token == "new-access-token"
    stored = store.load("kroger")
    assert stored["access_token"] == "new-access-token"
    # Kroger rotates refresh tokens - the NEW one must be what's persisted, never discarded.
    assert stored["refresh_token"] == "new-rotated-refresh-token"


@respx.mock
def test_get_valid_user_token_proactively_refreshes_near_expiry():
    settings = _settings()
    store = InMemoryTokenStore()
    store.save(
        "kroger",
        access_token="soon-to-expire",
        refresh_token="refresh-1",
        expires_at=dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=1),  # within 5-min window
        scope="cart.basic:write",
    )
    respx.post("https://api.kroger.com/v1/connect/oauth2/token").mock(
        return_value=httpx.Response(200, json={
            "access_token": "fresh-token",
            "refresh_token": "refresh-2",
            "expires_in": 1800,
        })
    )

    client = KrogerClient(settings, token_store=store)
    token = client.get_valid_user_token()

    assert token == "fresh-token"


@respx.mock
def test_refresh_failure_marks_token_invalid():
    settings = _settings()
    store = InMemoryTokenStore()
    store.save(
        "kroger",
        access_token="old-access-token",
        refresh_token="revoked-refresh-token",
        expires_at=dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1),
        scope="cart.basic:write",
    )
    respx.post("https://api.kroger.com/v1/connect/oauth2/token").mock(
        return_value=httpx.Response(400, json={"error": "invalid_grant"})
    )

    client = KrogerClient(settings, token_store=store)
    with pytest.raises(KrogerAuthError):
        client.refresh_user_token()

    assert store.load("kroger")["valid"] is False
