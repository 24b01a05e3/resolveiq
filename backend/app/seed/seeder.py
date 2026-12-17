"""Idempotent seeding of SIMULATED runbooks and historical incidents."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.memory.service import DuplicateMemoryError, MemoryService
from app.models import HistoricalResolution, Runbook
from app.seed.data import HISTORICAL, RUNBOOKS


def seed(db: Session, memory: MemoryService) -> dict:
    added_rb = 0
    for rb in RUNBOOKS:
        if db.get(Runbook, rb["id"]) is None:
            db.add(Runbook(**rb))
            added_rb += 1
    db.flush()
    added_h = 0
    existing = {r.incident_ref for r in db.query(HistoricalResolution.incident_ref).all()}
    for h in HISTORICAL:
        if h["incident_ref"] in existing:
            continue
        try:
            memory.add_resolution(db, actor="seed", source="seed", is_simulated=True,
                                  verified_by="seed-data" if h["outcome_status"].startswith("VERIFIED") else None,
                                  **h)
            added_h += 1
        except DuplicateMemoryError:
            pass
    db.flush()
    synced = memory.sync_index(db)
    return {"runbooks_added": added_rb, "historical_added": added_h, "index_synced": bool(synced)}
