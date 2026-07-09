"""Orchestrates the full weekly run: ingest -> score -> draft -> email."""
from __future__ import annotations

import datetime as dt
import logging
import secrets

from sqlalchemy.orm import Session

from app.config import get_settings
from app.email_utils import send_email
from app.kroger import KrogerClient
from app.models import Draft, DraftLine, Run
from app.security import make_draft_token
from jobs.habits import promote_learned_preferences
from jobs.ingest import run_ingest
from jobs.maintenance import mark_expired_drafts
from jobs.notify import send_draft_email
from jobs.score import score_deals

logger = logging.getLogger(__name__)


def create_draft(session: Session, run_date: dt.date, scored: list[dict]) -> Draft | None:
    settings = get_settings()
    above_threshold = [s for s in scored if s["score"] >= settings.deal_score_threshold]
    if not above_threshold:
        return None

    draft = Draft(run_date=run_date, status="pending", token=secrets.token_urlsafe(16))
    session.add(draft)
    session.flush()
    draft.token = make_draft_token(draft.id)

    for s in above_threshold:
        session.add(DraftLine(
            draft_id=draft.id,
            item_id=s["item_id"],
            promo_price=s["promo_price"],
            regular_price=s["regular_price"],
            llm_score=s["score"],
            llm_reason=s["reason"],
        ))
    session.commit()
    session.refresh(draft)
    return draft


def run_pipeline(session: Session) -> dict:
    settings = get_settings()
    run = Run(status="running")
    session.add(run)
    session.commit()

    try:
        mark_expired_drafts(session)
        promote_learned_preferences(session)

        kroger = KrogerClient(settings)
        ingest_result = run_ingest(session, kroger)

        run_date = dt.datetime.now(dt.timezone.utc).date()
        scored = score_deals(session, run_date)
        draft = create_draft(session, run_date, scored)
        if draft:
            send_draft_email(draft)

        run.status = "success"
        run.finished_at = dt.datetime.now(dt.timezone.utc)
        session.commit()
        return {
            "ingest": ingest_result,
            "scored": len(scored),
            "draft_id": draft.id if draft else None,
            "draft_lines": len(draft.lines) if draft else 0,
        }
    except Exception as exc:
        logger.exception("Pipeline run failed")
        run.status = "error"
        run.error = str(exc)
        run.finished_at = dt.datetime.now(dt.timezone.utc)
        session.commit()
        send_email(subject="Grocery deal aggregator: weekly run failed", html_body=f"<p>{exc}</p>")
        raise


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    from app.db import init_db, session_scope
    from app.seed_loader import load_seeds_if_empty

    init_db()
    with session_scope() as session:
        load_seeds_if_empty(session)
        result = run_pipeline(session)
        print(result)
