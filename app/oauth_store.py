from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy.orm import Session

from app.kroger import TokenStore
from app.models import OAuthToken


class SqlTokenStore(TokenStore):
    """TokenStore backed by the oauth_tokens table. Each call opens its own
    transaction via the provided session so refreshes are persisted immediately,
    per Kroger's rotating-refresh-token requirement (save before use)."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def _get_row(self, provider: str) -> OAuthToken | None:
        return self.session.query(OAuthToken).filter_by(provider=provider).one_or_none()

    def load(self, provider: str) -> dict[str, Any] | None:
        row = self._get_row(provider)
        if row is None:
            return None
        return {
            "access_token": row.access_token,
            "refresh_token": row.refresh_token,
            "expires_at": row.expires_at,
            "scope": row.scope,
            "valid": row.valid,
        }

    def save(self, provider: str, *, access_token: str, refresh_token: str | None,
              expires_at: dt.datetime, scope: str | None, valid: bool = True) -> None:
        row = self._get_row(provider)
        if row is None:
            row = OAuthToken(provider=provider)
            self.session.add(row)
        row.access_token = access_token
        row.refresh_token = refresh_token
        row.expires_at = expires_at
        row.scope = scope
        row.valid = valid
        self.session.commit()

    def mark_invalid(self, provider: str) -> None:
        row = self._get_row(provider)
        if row is not None:
            row.valid = False
            self.session.commit()
