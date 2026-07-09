from app.kroger import KrogerClient


def test_filter_promo_deals_keeps_only_true_discounts():
    products = [
        {"upc": "1", "items": [{"price": {"regular": 3.99, "promo": 2.99}}]},   # real deal
        {"upc": "2", "items": [{"price": {"regular": 3.99, "promo": 0}}]},       # promo=0 glitch, excluded
        {"upc": "3", "items": [{"price": {"regular": 3.99, "promo": 3.99}}]},    # no discount
        {"upc": "4", "items": [{"price": {"regular": None, "promo": 2.99}}]},    # missing regular
        {"upc": "5", "items": [{"price": {"regular": 5.00, "promo": 4.50}}]},    # real deal
    ]

    deals = KrogerClient.filter_promo_deals(products)

    assert {d["upc"] for d in deals} == {"1", "5"}


def test_filter_promo_deals_handles_empty_input():
    assert KrogerClient.filter_promo_deals([]) == []
