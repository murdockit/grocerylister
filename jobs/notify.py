"""Render and send the weekly draft email, and the post-submit confirmation email."""
from __future__ import annotations

from pathlib import Path

import jinja2

from app.config import get_settings
from app.email_utils import send_email
from app.models import Draft
from app.security import make_draft_token

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates" / "emails"
_env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATES_DIR), autoescape=True)


def send_draft_email(draft: Draft) -> None:
    settings = get_settings()
    token = draft.token or make_draft_token(draft.id)
    approve_url = f"{settings.app_base_url}/approve/{token}"

    lines = sorted(draft.lines, key=lambda l: l.llm_score, reverse=True)
    template = _env.get_template("draft.html")
    html = template.render(
        lines=lines,
        approve_url=approve_url,
        run_date=draft.run_date,
        auto_check_threshold=settings.auto_check_threshold,
    )
    savings = sum((l.regular_price or 0) - (l.promo_price or 0) for l in lines)
    send_email(
        subject=f"Grocery deals for {draft.run_date} — {len(lines)} items, ${savings:.2f} in potential savings",
        html_body=html,
    )


def send_confirmation_email(draft: Draft, results: list[dict]) -> None:
    settings = get_settings()
    template = _env.get_template("confirmation.html")
    html = template.render(results=results, run_date=draft.run_date, history_url=f"{settings.app_base_url}/history")
    ok = sum(1 for r in results if r["status"] == "ok")
    failed = len(results) - ok
    send_email(
        subject=f"Cart update for {draft.run_date}: {ok} added, {failed} failed",
        html_body=html,
    )


def send_reauth_email() -> None:
    settings = get_settings()
    url = f"{settings.app_base_url}/auth/kroger/start"
    send_email(
        subject="Action needed: reconnect your Kroger account",
        html_body=f'<p>Your Kroger authorization has expired or was revoked. '
                   f'<a href="{url}">Click here to reconnect</a> so approved items can keep being added to your cart.</p>',
    )
