"""Phase 4: turn accumulated `decisions` into a compact habit summary for the
scoring prompt, and auto-promote repeated approvals into `preferences`."""
from __future__ import annotations

import datetime as dt
from collections import defaultdict

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import Decision, Item, Preference

AUTO_PROMOTE_APPROVAL_COUNT = 3


def build_habit_summary(session: Session, max_items: int = 25) -> str:
    """Plain-text summary fed straight into the LLM prompt: approved vs.
    rejected history, typical prices paid, and replenishment cadence."""
    decisions = (
        session.query(Decision, Item)
        .join(Item, Decision.item_id == Item.id)
        .order_by(Decision.run_date.desc())
        .all()
    )
    if not decisions:
        return "No purchase history yet - this is the first run. Score generously on discount size and category fit alone."

    per_item: dict[int, list[tuple[Decision, Item]]] = defaultdict(list)
    for decision, item in decisions:
        per_item[item.id].append((decision, item))

    lines: list[str] = []
    today = dt.datetime.now(dt.timezone.utc).date()

    scored_items = sorted(
        per_item.items(),
        key=lambda kv: sum(1 for d, _ in kv[1] if d.approved),
        reverse=True,
    )[:max_items]

    for _, records in scored_items:
        item = records[0][1]
        approvals = [d for d, _ in records if d.approved]
        rejections = [d for d, _ in records if not d.approved]
        prices = [d.price for d in approvals if d.price]
        avg_price = sum(prices) / len(prices) if prices else None
        last_approved = max((d.run_date for d in approvals), default=None)
        days_since = (today - last_approved).days if last_approved else None

        parts = [f"{item.description} (upc={item.upc}):", f"approved {len(approvals)}x, rejected {len(rejections)}x."]
        if avg_price is not None:
            parts.append(f"usually pays ~${avg_price:.2f}.")
        if days_since is not None:
            parts.append(f"last bought {days_since} days ago.")
        lines.append(" ".join(parts))

    return "\n".join(lines)


def promote_learned_preferences(session: Session) -> int:
    """Any item approved AUTO_PROMOTE_APPROVAL_COUNT+ times becomes a learned
    preference keyword (if not already present), boosting future scoring."""
    approval_counts = (
        session.query(Decision.item_id, func.count(Decision.id).label("n"))
        .filter(Decision.approved.is_(True))
        .group_by(Decision.item_id)
        .having(func.count(Decision.id) >= AUTO_PROMOTE_APPROVAL_COUNT)
        .all()
    )
    promoted = 0
    for item_id, _count in approval_counts:
        existing = session.query(Preference).filter_by(item_id=item_id, source="learned").one_or_none()
        if existing:
            continue
        item = session.query(Item).get(item_id)
        if item is None:
            continue
        session.add(Preference(item_id=item_id, keyword=item.description, weight=1.5, source="learned"))
        promoted += 1
    session.commit()
    return promoted
