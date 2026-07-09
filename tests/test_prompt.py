import datetime as dt

from app.models import Item, PriceHistory
from jobs.score import build_prompt, get_current_deals


def _add_item(session, upc, description, regular, promo, run_date, category="Dairy"):
    item = Item(upc=upc, description=description, category=category, brand="Test")
    session.add(item)
    session.flush()
    session.add(PriceHistory(item_id=item.id, run_date=run_date, regular_price=regular, promo_price=promo))
    session.commit()
    return item


def test_get_current_deals_filters_and_sorts_by_discount(db_session):
    run_date = dt.date(2026, 7, 8)
    _add_item(db_session, "1", "Milk", 4.00, 2.00, run_date)   # 50% off
    _add_item(db_session, "2", "Eggs", 3.00, 2.70, run_date)   # 10% off
    _add_item(db_session, "3", "Bananas", 1.00, 0, run_date)   # excluded: promo 0
    _add_item(db_session, "4", "Bread", 3.00, 3.00, run_date)  # excluded: no discount

    deals = get_current_deals(db_session, run_date, limit=10)

    assert [d["upc"] for d in deals] == ["1", "2"]
    assert deals[0]["percent_off"] == 50


def test_get_current_deals_respects_limit(db_session):
    run_date = dt.date(2026, 7, 8)
    for i in range(5):
        _add_item(db_session, str(i), f"Item {i}", 10.0, 5.0, run_date)

    deals = get_current_deals(db_session, run_date, limit=2)
    assert len(deals) == 2


def test_build_prompt_includes_deals_and_habit_summary():
    deals = [{
        "upc": "123", "description": "Milk", "category": "Dairy", "brand": "Kroger",
        "regular_price": 4.0, "promo_price": 2.0, "percent_off": 50,
    }]
    prompt = build_prompt(deals, "habit summary text")

    assert "Milk" in prompt
    assert "upc=123" in prompt
    assert "50% off" in prompt
    assert "habit summary text" in prompt
