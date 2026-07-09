from __future__ import annotations

import datetime as dt
import logging

import httpx
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.kroger import KrogerAuthError, KrogerClient
from app.models import Decision, Draft, DraftLine
from app.oauth_store import SqlTokenStore
from app.security import read_draft_token
from jobs.notify import send_confirmation_email, send_reauth_email

logger = logging.getLogger(__name__)
router = APIRouter(tags=["approval"])

templates = Jinja2Templates(directory="templates")


def _load_draft_or_404(session: Session, token: str) -> Draft:
    settings = get_settings()
    max_age = settings.draft_expiry_days * 86400
    draft_id = read_draft_token(token, max_age)
    if draft_id is None:
        raise HTTPException(404, "This link has expired or is invalid.")
    draft = session.get(Draft, draft_id)
    if draft is None:
        raise HTTPException(404, "Draft not found.")
    return draft


@router.get("/approve/{token}", response_class=HTMLResponse)
def approve_page(token: str, request: Request, session: Session = Depends(get_session)) -> HTMLResponse:
    draft = _load_draft_or_404(session, token)
    settings = get_settings()
    if draft.status != "pending":
        return templates.TemplateResponse(
            request,
            "approve.html",
            {"draft": draft, "lines": [], "token": token,
             "already_done": True, "status": draft.status},
        )
    lines = sorted(draft.lines, key=lambda l: l.llm_score, reverse=True)
    return templates.TemplateResponse(
        request,
        "approve.html",
        {
            "draft": draft, "lines": lines, "token": token,
            "already_done": False, "auto_check_threshold": settings.auto_check_threshold,
        },
    )


@router.post("/submit", response_class=HTMLResponse)
async def submit(request: Request, token: str = Form(...), session: Session = Depends(get_session)) -> HTMLResponse:
    draft = _load_draft_or_404(session, token)
    if draft.status != "pending":
        raise HTTPException(400, "This draft has already been submitted or expired.")

    form = await request.form()
    approved_line_ids = {int(v) for k, v in form.multi_items() if k == "line_id"}

    settings = get_settings()
    kroger = KrogerClient(settings, token_store=SqlTokenStore(session))
    results = []

    for line in draft.lines:
        approved = line.id in approved_line_ids
        line.approved = approved
        session.add(Decision(
            item_id=line.item_id,
            run_date=draft.run_date,
            approved=approved,
            price=line.promo_price if approved else None,
        ))

        if not approved:
            line.cart_status = "skipped"
            continue

        try:
            kroger.add_to_cart(line.item.upc)
            line.cart_status = "ok"
            results.append({"description": line.item.description, "status": "ok"})
        except KrogerAuthError:
            line.cart_status = "failed"
            results.append({"description": line.item.description, "status": "failed", "error": "Kroger authorization expired"})
            send_reauth_email()
        except httpx.HTTPError as exc:
            line.cart_status = "failed"
            results.append({"description": line.item.description, "status": "failed", "error": str(exc)})

    draft.status = "submitted"
    session.commit()

    if results:
        send_confirmation_email(draft, results)

    return templates.TemplateResponse(request, "confirm.html", {"results": results, "draft": draft})


@router.get("/history", response_class=HTMLResponse)
def history(request: Request, session: Session = Depends(get_session)) -> HTMLResponse:
    drafts = session.query(Draft).order_by(Draft.run_date.desc()).limit(52).all()
    rows = []
    for draft in drafts:
        approved_lines = [l for l in draft.lines if l.approved]
        savings = sum((l.regular_price or 0) - (l.promo_price or 0) for l in approved_lines)
        rows.append({
            "draft": draft,
            "approved_count": len(approved_lines),
            "total_count": len(draft.lines),
            "savings": savings,
        })
    return templates.TemplateResponse(request, "history.html", {"rows": rows})
