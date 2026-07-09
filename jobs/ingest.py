"""Phase 1: pull promo-priced products from Kroger for the configured store
and persist them (items + price_history)."""
from __future__ import annotations

import datetime as dt
import logging

from sqlalchemy.orm import Session

from app.config import get_settings
from app.kroger import KrogerClient
from app.models import Item, Preference, PriceHistory

logger = logging.getLogger(__name__)


def search_terms(session: Session) -> list[str]:
    terms = {p.keyword for p in session.query(Preference).filter(Preference.keyword.isnot(None))}
    return sorted(terms)


def upsert_product(session: Session, product: dict, run_date: dt.date) -> Item:
    upc = product["upc"]
    item = session.query(Item).filter_by(upc=upc).one_or_none()
    if item is None:
        item = Item(
            upc=upc,
            description=product.get("description", ""),
            category=(product.get("categories") or [None])[0],
            brand=product.get("brand"),
        )
        session.add(item)
        session.flush()
    else:
        item.description = product.get("description", item.description)
        item.brand = product.get("brand", item.brand)

    price = (product.get("items") or [{}])[0].get("price", {})
    session.add(PriceHistory(
        item_id=item.id,
        run_date=run_date,
        regular_price=price.get("regular"),
        promo_price=price.get("promo"),
    ))
    return item


def run_ingest(session: Session, kroger: KrogerClient | None = None) -> dict:
    settings = get_settings()
    kroger = kroger or KrogerClient(settings)
    terms = search_terms(session)
    run_date = dt.datetime.now(dt.timezone.utc).date()

    total_products = 0
    total_deals = 0
    seen_upcs: set[str] = set()

    for term in terms:
        products = kroger.search_products(term, settings.kroger_location_id)
        total_products += len(products)
        deals = kroger.filter_promo_deals(products)
        for product in deals:
            if product["upc"] in seen_upcs:
                continue
            seen_upcs.add(product["upc"])
            upsert_product(session, product, run_date)
            total_deals += 1

    session.commit()
    logger.info("Ingest complete: %d terms, %d products scanned, %d deals found", len(terms), total_products, total_deals)
    return {"terms": len(terms), "products_scanned": total_products, "deals_found": total_deals}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    from app.db import init_db, session_scope
    from app.seed_loader import load_seeds_if_empty

    init_db()
    with session_scope() as session:
        load_seeds_if_empty(session)
        result = run_ingest(session)
        print(result)
