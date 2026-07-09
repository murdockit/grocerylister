import datetime as dt

from app.llm import DealScore
from app.models import Item, PriceHistory
from jobs.score import score_deals


class FakeLLMClient:
    """Stands in for GeminiClient: implements the same LLMClient protocol
    (score_deals(prompt) -> list[DealScore]) without hitting the network."""

    def __init__(self, scores: list[DealScore]):
        self._scores = scores
        self.last_prompt: str | None = None

    def score_deals(self, prompt: str) -> list[DealScore]:
        self.last_prompt = prompt
        return self._scores


def _seed_deal(session, run_date):
    item = Item(upc="0001", description="Milk", category="Dairy", brand="Kroger")
    session.add(item)
    session.flush()
    session.add(PriceHistory(item_id=item.id, run_date=run_date, regular_price=4.0, promo_price=2.0))
    session.commit()
    return item


def test_score_deals_parses_structured_output(db_session):
    run_date = dt.date(2026, 7, 8)
    _seed_deal(db_session, run_date)

    fake_client = FakeLLMClient([
        DealScore(upc="0001", score=87, reason="Great milk deal, usually buy weekly"),
    ])

    results = score_deals(db_session, run_date, llm_client=fake_client)

    assert len(results) == 1
    assert results[0]["upc"] == "0001"
    assert results[0]["score"] == 87
    assert "milk" in results[0]["reason"].lower()

    # Confirms the deal list (with the UPC) actually reached the LLM prompt
    assert "upc=0001" in fake_client.last_prompt


def test_score_deals_clamps_out_of_range_scores(db_session):
    run_date = dt.date(2026, 7, 8)
    _seed_deal(db_session, run_date)

    fake_client = FakeLLMClient([DealScore(upc="0001", score=150, reason="test")])
    results = score_deals(db_session, run_date, llm_client=fake_client)

    assert results[0]["score"] == 100


def test_score_deals_returns_empty_when_no_deals(db_session):
    run_date = dt.date(2026, 7, 8)
    fake_client = FakeLLMClient([])
    results = score_deals(db_session, run_date, llm_client=fake_client)
    assert results == []


def test_score_deals_skips_upcs_the_llm_didnt_return(db_session):
    run_date = dt.date(2026, 7, 8)
    _seed_deal(db_session, run_date)

    # LLM scored a UPC that isn't in this week's deals - should be ignored, not crash.
    fake_client = FakeLLMClient([DealScore(upc="9999", score=50, reason="unrelated")])
    results = score_deals(db_session, run_date, llm_client=fake_client)
    assert results == []
