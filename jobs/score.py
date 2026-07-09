"""Phase 2: score this week's deals against the household's habit profile
using an LLM (see app/llm.py), asking for strict structured JSON output."""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import jinja2
from sqlalchemy.orm import Session

from app.llm import LLMClient, GeminiClient
from app.models import Item, PriceHistory
from jobs.habits import build_habit_summary

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "scoring_prompt.md"


def get_current_deals(session: Session, run_date: dt.date, limit: int) -> list[dict[str, Any]]:
    rows = (
        session.query(PriceHistory, Item)
        .join(Item, PriceHistory.item_id == Item.id)
        .filter(PriceHistory.run_date == run_date)
        .filter(PriceHistory.promo_price.isnot(None))
        .filter(PriceHistory.regular_price.isnot(None))
        .all()
    )
    deals = []
    for price, item in rows:
        if not price.regular_price or not price.promo_price or price.promo_price <= 0:
            continue
        if price.promo_price >= price.regular_price:
            continue
        percent_off = round(100 * (1 - price.promo_price / price.regular_price))
        deals.append({
            "item_id": item.id,
            "upc": item.upc,
            "description": item.description,
            "category": item.category,
            "brand": item.brand,
            "regular_price": price.regular_price,
            "promo_price": price.promo_price,
            "percent_off": percent_off,
        })
    deals.sort(key=lambda d: d["percent_off"], reverse=True)
    return deals[:limit]


def build_prompt(deals: list[dict[str, Any]], habit_summary: str) -> str:
    template = jinja2.Template(PROMPT_PATH.read_text())
    return template.render(deals=deals, habit_summary=habit_summary)


def score_deals(session: Session, run_date: dt.date | None = None, llm_client: LLMClient | None = None) -> list[dict[str, Any]]:
    from app.config import get_settings

    settings = get_settings()
    run_date = run_date or dt.datetime.now(dt.timezone.utc).date()

    deals = get_current_deals(session, run_date, settings.max_deals_scored)
    if not deals:
        return []

    habit_summary = build_habit_summary(session)
    prompt = build_prompt(deals, habit_summary)

    llm_client = llm_client or GeminiClient(settings)
    scores = llm_client.score_deals(prompt)

    scores_by_upc = {s.upc: s for s in scores}
    results = []
    for deal in deals:
        score_entry = scores_by_upc.get(deal["upc"])
        if score_entry is None:
            continue
        results.append({
            "item_id": deal["item_id"],
            "upc": deal["upc"],
            "regular_price": deal["regular_price"],
            "promo_price": deal["promo_price"],
            "score": max(0, min(100, int(score_entry.score))),
            "reason": score_entry.reason,
        })
    return results
