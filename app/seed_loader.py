from __future__ import annotations

from pathlib import Path

import yaml
from sqlalchemy.orm import Session

from app.models import Preference

SEEDS_PATH = Path(__file__).resolve().parent.parent / "seeds.yaml"


def load_seeds_if_empty(session: Session, path: Path = SEEDS_PATH) -> int:
    """Populate `preferences` from seeds.yaml on first run only. Returns rows created."""
    if session.query(Preference).count() > 0:
        return 0
    if not path.exists():
        return 0

    data = yaml.safe_load(path.read_text()) or {}
    created = 0
    for cat in data.get("categories", []):
        session.add(Preference(category=cat["name"], weight=cat.get("weight", 1.0), source="seed"))
        created += 1
    for kw in data.get("keywords", []):
        session.add(Preference(keyword=kw["term"], weight=kw.get("weight", 1.0), source="seed"))
        created += 1
    session.commit()
    return created
