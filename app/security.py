from __future__ import annotations

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import get_settings


def _serializer() -> URLSafeTimedSerializer:
    settings = get_settings()
    return URLSafeTimedSerializer(settings.app_secret, salt="draft-approval")


def make_draft_token(draft_id: int) -> str:
    return _serializer().dumps({"draft_id": draft_id})


def read_draft_token(token: str, max_age_seconds: int) -> int | None:
    try:
        data = _serializer().loads(token, max_age=max_age_seconds)
    except (BadSignature, SignatureExpired):
        return None
    return data.get("draft_id")
