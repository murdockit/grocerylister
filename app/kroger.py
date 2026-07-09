"""All Kroger-API-specific details are isolated in this module.

Verified against public documentation / search results as of build time:
  - Token endpoint: POST {api_base}/connect/oauth2/token
    Basic auth header = base64(client_id:client_secret), form-urlencoded body.
  - grant_type=client_credentials + scope=product.compact -> read-only token
    for Products/Locations APIs (no refresh token issued).
  - grant_type=authorization_code (user consent, scope cart.basic:write) DOES
    issue a refresh_token. Kroger rotates the refresh token on every refresh -
    the new one must be persisted before the new access token is used.
  - Authorize endpoint: GET {api_base}/connect/oauth2/authorize
  - Products: GET {api_base}/products?filter.term=&filter.locationId=&filter.limit=&filter.start=
    Response: {"data": [{"upc", "description", "brand", "categories": [...],
    "items": [{"price": {"regular", "promo"}, ...}]}], "meta": {"pagination": {...}}}
    filter.locationId is required to get location-specific (promo) pricing.
  - Locations: GET {api_base}/locations?filter.zipCode.near=&filter.radiusInMiles=&filter.limit=
  - Cart: PUT {api_base}/cart/add, scope cart.basic:write, body
    {"items": [{"upc": "...", "quantity": 1, "modality": "PICKUP"}]}, 204 on success.

Because the Kroger developer portal is a JS-rendered SPA that couldn't be
crawled at build time, re-verify these paths against developer.kroger.com
before relying on this in production, especially the Cart API body/response.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import time
from pathlib import Path
from typing import Any

import httpx

from app.config import Settings, get_settings

MOCK_FIXTURES_PATH = Path(__file__).resolve().parent.parent / "db" / "fixtures" / "mock_products.json"


class KrogerAuthError(Exception):
    """Raised when Kroger auth fails in a way that requires user re-auth."""


class TokenStore:
    """Persistence boundary for OAuth tokens. Implemented against SQLAlchemy in app.oauth_store."""

    def load(self, provider: str) -> dict[str, Any] | None:
        raise NotImplementedError

    def save(self, provider: str, *, access_token: str, refresh_token: str | None,
              expires_at: dt.datetime, scope: str | None, valid: bool = True) -> None:
        raise NotImplementedError

    def mark_invalid(self, provider: str) -> None:
        raise NotImplementedError


class InMemoryTokenStore(TokenStore):
    def __init__(self) -> None:
        self._data: dict[str, dict[str, Any]] = {}

    def load(self, provider: str) -> dict[str, Any] | None:
        return self._data.get(provider)

    def save(self, provider: str, *, access_token: str, refresh_token: str | None,
              expires_at: dt.datetime, scope: str | None, valid: bool = True) -> None:
        self._data[provider] = {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_at": expires_at,
            "scope": scope,
            "valid": valid,
        }

    def mark_invalid(self, provider: str) -> None:
        if provider in self._data:
            self._data[provider]["valid"] = False


class KrogerClient:
    PROVIDER = "kroger"

    def __init__(self, settings: Settings | None = None, token_store: TokenStore | None = None,
                 http_client: httpx.Client | None = None) -> None:
        self.settings = settings or get_settings()
        self.token_store = token_store or InMemoryTokenStore()
        self._http = http_client or httpx.Client(base_url=self.settings.kroger_api_base, timeout=20.0)
        self._client_credentials_token: str | None = None
        self._client_credentials_expires_at: dt.datetime | None = None

    def close(self) -> None:
        self._http.close()

    def _request_with_retry(self, method: str, url: str, *, max_attempts: int = 3, **kwargs: Any) -> httpx.Response:
        """Retry on 429 with exponential backoff, honoring Retry-After when present."""
        for attempt in range(max_attempts):
            resp = self._http.request(method, url, **kwargs)
            if resp.status_code != 429 or attempt == max_attempts - 1:
                return resp
            delay = float(resp.headers.get("Retry-After", 2 ** attempt))
            time.sleep(delay)
        return resp

    # ---- Basic-auth token exchange -------------------------------------------------

    def _basic_auth_header(self) -> str:
        raw = f"{self.settings.kroger_client_id}:{self.settings.kroger_client_secret}".encode()
        return "Basic " + base64.b64encode(raw).decode()

    def _token_request(self, data: dict[str, str]) -> dict[str, Any]:
        resp = self._http.post(
            "/connect/oauth2/token",
            data=data,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": self._basic_auth_header(),
            },
        )
        if resp.status_code >= 400:
            raise KrogerAuthError(f"Kroger token request failed: {resp.status_code} {resp.text}")
        return resp.json()

    # ---- Client-credentials grant (product.compact) --------------------------------

    def get_client_credentials_token(self, scope: str = "product.compact") -> str:
        now = dt.datetime.now(dt.timezone.utc)
        if (
            self._client_credentials_token
            and self._client_credentials_expires_at
            and now < self._client_credentials_expires_at - dt.timedelta(seconds=60)
        ):
            return self._client_credentials_token

        payload = self._token_request({"grant_type": "client_credentials", "scope": scope})
        self._client_credentials_token = payload["access_token"]
        self._client_credentials_expires_at = now + dt.timedelta(seconds=payload.get("expires_in", 1800))
        return self._client_credentials_token

    # ---- Authorization-code grant (cart.basic:write) --------------------------------

    def build_authorize_url(self, state: str, scope: str = "cart.basic:write") -> str:
        base = self.settings.kroger_api_base.replace("/v1", "")
        params = {
            "scope": scope,
            "response_type": "code",
            "client_id": self.settings.kroger_client_id,
            "redirect_uri": self.settings.kroger_redirect_uri,
            "state": state,
        }
        query = "&".join(f"{k}={httpx.QueryParams({k: v})[k]}" for k, v in params.items())
        return f"{base}/v1/connect/oauth2/authorize?{query}"

    def exchange_code_for_token(self, code: str) -> dict[str, Any]:
        payload = self._token_request({
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.settings.kroger_redirect_uri,
        })
        self._persist_token(payload)
        return payload

    def _persist_token(self, payload: dict[str, Any]) -> None:
        now = dt.datetime.now(dt.timezone.utc)
        expires_at = now + dt.timedelta(seconds=payload.get("expires_in", 1800))
        # Kroger rotates refresh tokens on every refresh; if a response omits one
        # (shouldn't happen for authorization_code/refresh_token grants), keep the old one.
        refresh_token = payload.get("refresh_token")
        if refresh_token is None:
            existing = self.token_store.load(self.PROVIDER)
            refresh_token = existing.get("refresh_token") if existing else None
        self.token_store.save(
            self.PROVIDER,
            access_token=payload["access_token"],
            refresh_token=refresh_token,
            expires_at=expires_at,
            scope=payload.get("scope"),
            valid=True,
        )

    def refresh_user_token(self) -> str:
        """Refresh the cart-scoped user token. Persists new tokens BEFORE returning
        the access token, per Kroger's rotating-refresh-token requirement."""
        stored = self.token_store.load(self.PROVIDER)
        if not stored or not stored.get("refresh_token"):
            raise KrogerAuthError("No refresh token on file; user must re-authorize")
        try:
            payload = self._token_request({
                "grant_type": "refresh_token",
                "refresh_token": stored["refresh_token"],
            })
        except KrogerAuthError:
            self.token_store.mark_invalid(self.PROVIDER)
            raise
        self._persist_token(payload)
        return payload["access_token"]

    def get_valid_user_token(self) -> str:
        """Proactive refresh: refresh if within 5 minutes of expiry or missing."""
        stored = self.token_store.load(self.PROVIDER)
        if not stored or not stored.get("valid", True):
            raise KrogerAuthError("Kroger authorization is invalid; user must re-authorize")
        now = dt.datetime.now(dt.timezone.utc)
        expires_at = stored.get("expires_at")
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=dt.timezone.utc)
        if not stored.get("access_token") or expires_at is None or now >= expires_at - dt.timedelta(minutes=5):
            return self.refresh_user_token()
        return stored["access_token"]

    # ---- Locations -------------------------------------------------------------------

    def search_locations(self, zip_code: str, radius_miles: int = 10, limit: int = 10) -> list[dict[str, Any]]:
        if self.settings.mock_kroger:
            return [{
                "locationId": "01400943",
                "name": "Mock Kroger - Main St",
                "address": {"zipCode": zip_code},
                "chain": "KROGER",
            }]
        token = self.get_client_credentials_token("product.compact")
        resp = self._http.get(
            "/locations",
            params={
                "filter.zipCode.near": zip_code,
                "filter.radiusInMiles": radius_miles,
                "filter.limit": limit,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        resp.raise_for_status()
        return resp.json().get("data", [])

    # ---- Products / deals --------------------------------------------------------------

    def _mock_products_for_term(self, term: str) -> list[dict[str, Any]]:
        fixtures = json.loads(MOCK_FIXTURES_PATH.read_text())
        return fixtures.get(term.lower(), [])

    def search_products(self, term: str, location_id: str, limit: int = 50, start: int = 0) -> list[dict[str, Any]]:
        if self.settings.mock_kroger:
            return self._mock_products_for_term(term)

        token = self.get_client_credentials_token("product.compact")
        params = {
            "filter.term": term,
            "filter.locationId": location_id,
            "filter.limit": limit,
            "filter.start": start,
        }
        resp = self._request_with_retry("GET", "/products", params=params, headers={"Authorization": f"Bearer {token}"})
        if resp.status_code == 401:
            # Client-credentials tokens shouldn't 401 mid-lifetime, but be defensive.
            self._client_credentials_token = None
            token = self.get_client_credentials_token("product.compact")
            resp = self._request_with_retry("GET", "/products", params=params, headers={"Authorization": f"Bearer {token}"})
        resp.raise_for_status()
        return resp.json().get("data", [])

    @staticmethod
    def filter_promo_deals(products: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """A 'deal' = promo price present, > 0, and strictly less than regular price."""
        deals = []
        for product in products:
            for item in product.get("items", []):
                price = item.get("price") or {}
                regular = price.get("regular")
                promo = price.get("promo")
                if regular and promo and 0 < promo < regular:
                    deals.append(product)
                    break
        return deals

    # ---- Cart ----------------------------------------------------------------------

    def add_to_cart(self, upc: str, quantity: int = 1, modality: str = "PICKUP") -> None:
        if self.settings.mock_kroger:
            return
        token = self.get_valid_user_token()
        body = {"items": [{"upc": upc, "quantity": quantity, "modality": modality}]}
        resp = self._request_with_retry("PUT", "/cart/add", json=body, headers={"Authorization": f"Bearer {token}"})
        if resp.status_code == 401:
            token = self.refresh_user_token()
            resp = self._request_with_retry("PUT", "/cart/add", json=body, headers={"Authorization": f"Bearer {token}"})
        resp.raise_for_status()
