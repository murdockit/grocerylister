import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from app.models import Item, PriceHistory
from jobs.score import score_deals


@dataclass
class FakeToolUseBlock:
    input: dict
    type: str = "tool_use"
    name: str = "score_deals"


@dataclass
class FakeMessage:
    content: list = field(default_factory=list)


class FakeMessages:
    def __init__(self, response: FakeMessage):
        self._response = response
        self.last_kwargs: dict[str, Any] | None = None

    def create(self, **kwargs):
        self.last_kwargs = kwargs
        return self._response


class FakeAnthropicClient:
    def __init__(self, response: FakeMessage):
        self.messages = FakeMessages(response)


def _seed_deal(session, run_date):
    item = Item(upc="0001", description="Milk", category="Dairy", brand="Kroger")
    session.add(item)
    session.flush()
    session.add(PriceHistory(item_id=item.id, run_date=run_date, regular_price=4.0, promo_price=2.0))
    session.commit()
    return item


def test_score_deals_parses_forced_tool_call(db_session):
    run_date = dt.date(2026, 7, 8)
    _seed_deal(db_session, run_date)

    fake_response = FakeMessage(content=[
        FakeToolUseBlock(input={"scores": [{"upc": "0001", "score": 87, "reason": "Great milk deal, usually buy weekly"}]})
    ])
    fake_client = FakeAnthropicClient(fake_response)

    results = score_deals(db_session, run_date, client=fake_client)

    assert len(results) == 1
    assert results[0]["upc"] == "0001"
    assert results[0]["score"] == 87
    assert "milk" in results[0]["reason"].lower()

    # Confirms the tool call was forced, not left to auto tool_choice
    assert fake_client.messages.last_kwargs["tool_choice"] == {"type": "tool", "name": "score_deals"}


def test_score_deals_clamps_out_of_range_scores(db_session):
    run_date = dt.date(2026, 7, 8)
    _seed_deal(db_session, run_date)

    fake_response = FakeMessage(content=[
        FakeToolUseBlock(input={"scores": [{"upc": "0001", "score": 150, "reason": "test"}]})
    ])
    results = score_deals(db_session, run_date, client=FakeAnthropicClient(fake_response))

    assert results[0]["score"] == 100


def test_score_deals_returns_empty_when_no_deals(db_session):
    run_date = dt.date(2026, 7, 8)
    fake_client = FakeAnthropicClient(FakeMessage(content=[]))
    results = score_deals(db_session, run_date, client=fake_client)
    assert results == []
