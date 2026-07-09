"""Phase 2: score this week's deals against the household's habit profile
using the Anthropic API, with a forced tool call for strict JSON output."""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import anthropic
import jinja2
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Item, PriceHistory
from jobs.habits import build_habit_summary

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "scoring_prompt.md"

SCORE_DEALS_TOOL = {
    "name": "score_deals",
    "description": "Report a 0-100 buy-worthiness score and a short reason for every deal listed in the prompt, in the same order.",
    "input_schema": {
        "type": "object",
        "properties": {
            "scores": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "upc": {"type": "string", "description": "UPC copied verbatim from the deal list"},
                        "score": {"type": "integer", "description": "0-100 buy-worthiness score"},
                        "reason": {"type": "string", "description": "One-sentence reason, <=140 chars"},
                    },
                    "required": ["upc", "score", "reason"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["scores"],
        "additionalProperties": False,
    },
    "strict": True,
}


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


def score_deals(session: Session, run_date: dt.date | None = None, client: "anthropic.Anthropic | None" = None) -> list[dict[str, Any]]:
    settings = get_settings()
    run_date = run_date or dt.datetime.now(dt.timezone.utc).date()

    deals = get_current_deals(session, run_date, settings.max_deals_scored)
    if not deals:
        return []

    habit_summary = build_habit_summary(session)
    prompt = build_prompt(deals, habit_summary)

    client = client or anthropic.Anthropic(api_key=settings.anthropic_api_key)
    response = client.messages.create(
        model=settings.anthropic_model,
        max_tokens=8000,
        thinking={"type": "disabled"},
        tools=[SCORE_DEALS_TOOL],
        tool_choice={"type": "tool", "name": "score_deals"},
        messages=[{"role": "user", "content": prompt}],
    )

    tool_use = next((b for b in response.content if b.type == "tool_use" and b.name == "score_deals"), None)
    if tool_use is None:
        return []

    scores_by_upc = {s["upc"]: s for s in tool_use.input.get("scores", [])}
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
            "score": max(0, min(100, int(score_entry["score"]))),
            "reason": score_entry["reason"],
        })
    return results
