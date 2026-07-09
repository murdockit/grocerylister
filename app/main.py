from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import get_settings
from app.db import init_db, session_scope
from app.seed_loader import load_seeds_if_empty

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    with session_scope() as session:
        created = load_seeds_if_empty(session)
        if created:
            logger.info("Seeded %d preference rows from seeds.yaml", created)

    settings = get_settings()
    if settings.scheduler_enabled:
        from app.scheduler import start_scheduler, stop_scheduler
        start_scheduler()
        yield
        stop_scheduler()
    else:
        yield


app = FastAPI(title="Weekly Ad Deal Aggregator", lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


from app.routes import approval, auth  # noqa: E402  (registered after app creation)

app.include_router(approval.router)
app.include_router(auth.router)
