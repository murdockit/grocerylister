"""Kroger authorization-code flow: one interactive browser login, then
automatic refresh (see app.kroger for the refresh/rotation logic)."""
from __future__ import annotations

import logging
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.kroger import KrogerAuthError, KrogerClient
from app.oauth_store import SqlTokenStore

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth/kroger", tags=["auth"])

_pending_states: set[str] = set()


@router.get("/start")
def start(session: Session = Depends(get_session)) -> RedirectResponse:
    kroger = KrogerClient(get_settings(), token_store=SqlTokenStore(session))
    state = secrets.token_urlsafe(16)
    _pending_states.add(state)
    return RedirectResponse(kroger.build_authorize_url(state))


@router.get("/callback")
def callback(request: Request, session: Session = Depends(get_session)) -> HTMLResponse:
    code = request.query_params.get("code")
    state = request.query_params.get("state")
    error = request.query_params.get("error")

    if error:
        raise HTTPException(400, f"Kroger authorization denied: {error}")
    if not code or state not in _pending_states:
        raise HTTPException(400, "Missing or invalid authorization code/state")
    _pending_states.discard(state)

    kroger = KrogerClient(get_settings(), token_store=SqlTokenStore(session))
    try:
        kroger.exchange_code_for_token(code)
    except KrogerAuthError as exc:
        logger.exception("Kroger token exchange failed")
        raise HTTPException(400, str(exc)) from exc

    return HTMLResponse("<p>Kroger account connected. You can close this tab.</p>")
