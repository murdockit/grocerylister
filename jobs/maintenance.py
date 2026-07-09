"""Phase 4: housekeeping run alongside the weekly pipeline."""
from __future__ import annotations

import datetime as dt

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Draft


def mark_expired_drafts(session: Session) -> int:
    settings = get_settings()
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=settings.draft_expiry_days)
    expired = (
        session.query(Draft)
        .filter(Draft.status == "pending", Draft.created_at < cutoff)
        .all()
    )
    for draft in expired:
        draft.status = "expired"
    session.commit()
    return len(expired)
