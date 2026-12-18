"""Hindsight memory backend. A fake in-memory Hindsight client stands in for the server
(retain / recall / reflect / documents / banks), so these tests need no network."""
from types import SimpleNamespace as NS

import pytest

from app import database
from app.agents.memory_agent import MemoryAgent
from app.memory import vector_store as vs_module
from app.memory.hindsight_store import HindsightVectorStore
from app.memory.service import MemoryService, set_memory_service
from app.memory.vector_store import tokenize
from app.models import MemoryReflection
from app.orchestrator import IncidentOrchestrator
from app.seed.seeder import seed
from tests.helpers import make_incident


class FakeHindsight:
    """Keyword-overlap recall over retained documents; records every call."""

    def __init__(self):
        self.docs, self.calls, self.banks = {}, [], set()
        fake = self

        class Docs:
            async def delete_document(self, bank_id, document_id):
                fake.calls.append(("delete", document_id)); fake.docs.pop(document_id, None)

            async def list_documents(self, bank_id, limit=None, cursor=None):
                return NS(total=len(fake.docs), items=[NS(id=d) for d in fake.docs], next_cursor=None)

        class Banks:
            async def delete_bank(self, bank_id):
                fake.calls.append(("delete_bank", bank_id)); fake.docs.clear()

        self.documents, self.banks_api = Docs(), Banks()
        self.banks = self.banks_api

    async def aget_version(self):
        return NS(api_version="1.3.2-fake")

    async def acreate_bank(self, bank_id, mission=None):
        self.calls.append(("create_bank", bank_id))

    async def aretain(self, bank_id, content, document_id, update_mode, context, metadata, tags, **kw):
        self.retain_kwargs = kw
        assert update_mode == "replace"
        self.calls.append(("retain", document_id, tuple(tags)))
        self.docs[document_id] = (content, metadata, tags)

    async def arecall(self, bank_id, query, max_tokens, budget):
        q = set(tokenize(query))
        out = []
        for did, (text, meta, tags) in self.docs.items():
            t = set(tokenize(text))
            sem = len(q & t) / len(q | t) if q and t else 0.0
            if sem > 0:
                out.append(NS(document_id=did, metadata=meta, tags=tags, text=text,
                              scores=NS(semantic=sem, final=sem)))
        out.sort(key=lambda r: r.scores.semantic, reverse=True)
        return NS(results=out)

    async def areflect(self, bank_id, query, context=None, budget="low"):
        self.calls.append(("reflect", query))
        return NS(text="Increasing the DB pool worked before (INC-102); restarting did not (INC-101).")


@pytest.fixture
def hs_env(env, monkeypatch):
    fake = FakeHindsight()
    store = HindsightVectorStore("http://fake", "test-bank", client=fake, timeout=5)
    memory = MemoryService(store)
    set_memory_service(memory)
    with database.session_scope() as s:
        for r in s.query(__import__("app.models", fromlist=["HistoricalResolution"]).HistoricalResolution):
            memory.index_record(s, r)
    yield fake, memory
    set_memory_service(env["memory"])


def test_seed_history_is_retained_into_hindsight_with_tags(hs_env):
    fake, memory = hs_env
    retains = [c for c in fake.calls if c[0] == "retain"]
    assert len(retains) == 11  # the 11 simulated historical incidents
    assert any("outcome:VERIFIED_FAILURE" in c[2] for c in retains)
    assert memory.vector.count() == 11


def test_pipeline_recalls_from_hindsight_and_stores_reflection(hs_env, db):
    fake, memory = hs_env
    inc = make_incident(db)
    IncidentOrchestrator(memory=MemoryAgent(memory)).process(db, inc.id)
    refl = db.query(MemoryReflection).filter_by(incident_id=inc.id).one()
    assert refl.backend == "hindsight" and "INC-102" in refl.text
    # Ranking still comes from verified outcomes: pool increase beats the failed restart.
    from app.services.reporting import incident_report
    recs = {r["recommendation_id"]: r["score"] for r in incident_report(db, inc)["recommendations"]}
    assert recs["REC-RB-DB-001"] > recs["REC-RB-DB-002"]


def test_postmortem_learning_is_retained_into_hindsight(hs_env, client):
    fake, memory = hs_env
    from tests.helpers import PM_SUCCESS
    inc = client.post("/api/incidents/demo/payment_api_degradation").json()["incident"]
    rid = "REC-RB-DB-001"
    a = client.post(f"/api/incidents/{inc['id']}/remediation/approve",
                    json={"recommendation_id": rid, "approver": "alice.sre"}).json()
    aid = a["id"] if "id" in a else a["action"]["id"]
    client.post(f"/api/remediation/{aid}/execute"); client.post(f"/api/remediation/{aid}/verify")
    before = len([c for c in fake.calls if c[0] == "retain"])
    r = client.post(f"/api/incidents/{inc['id']}/postmortem", json=PM_SUCCESS)
    assert r.status_code in (200, 201), r.text
    assert len([c for c in fake.calls if c[0] == "retain"]) == before + 1
    sim = client.get(f"/api/memory/similar/{inc['id']}").json()
    assert sim["memory_backend"] == "hindsight" and sim["reflection"]


def test_reflection_failure_never_breaks_the_pipeline(hs_env, db):
    fake, memory = hs_env

    async def boom(**kw):
        raise TimeoutError("reflect timed out")
    fake.areflect = boom
    inc = make_incident(db)
    IncidentOrchestrator(memory=MemoryAgent(memory)).process(db, inc.id)
    assert inc.status == "AWAITING_APPROVAL"
    assert "timed out" in db.query(MemoryReflection).filter_by(incident_id=inc.id).one().error


def test_deactivated_memory_is_deleted_from_hindsight(hs_env, db):
    fake, memory = hs_env
    from app.models import HistoricalResolution
    rec = db.query(HistoricalResolution).filter_by(incident_ref="INC-103").one()
    memory.correct(db, rec.id, reason="duplicate", actor="bob", is_active=False)
    assert ("delete", rec.id) in fake.calls


def test_unreachable_hindsight_falls_back_to_local_and_says_so(env, monkeypatch, db):
    monkeypatch.setattr(vs_module.settings, "vector_backend", "hindsight")
    monkeypatch.setattr(vs_module.settings, "hindsight_url", "http://127.0.0.1:9")  # nothing listens here
    monkeypatch.setattr(vs_module.settings, "hindsight_timeout", 3.0)
    memory = MemoryService()
    st = memory.status(db)
    assert st["vector_backend"] == "local"
    assert st["degraded"] and "Hindsight unavailable" in st["degraded_reason"]
    assert st["hindsight"]["connected"] is False


def test_switching_to_hindsight_reindexes_existing_records(env, db):
    fake = FakeHindsight()
    memory = MemoryService(HindsightVectorStore("http://fake", "test-bank", client=fake, timeout=5))
    out = seed(db, memory)  # records already exist in SQLite from the local-index fixture
    assert out["historical_added"] == 0 and out["index_synced"] is True
    assert memory.vector.count() == 11
    assert seed(db, memory)["index_synced"] is False  # already in sync: no second rebuild


def test_sync_resends_only_missing_records_without_wiping(env, db):
    fake = FakeHindsight()
    memory = MemoryService(HindsightVectorStore("http://fake", "test-bank", client=fake, timeout=5))
    seed(db, memory)
    lost = sorted(fake.docs)[:3]
    for d in lost:  # e.g. retains that failed on a provider quota
        fake.docs.pop(d)
    fake.calls.clear()
    seed(db, memory)
    assert not any(c[0] == "delete_bank" for c in fake.calls)
    assert sorted(c[1] for c in fake.calls if c[0] == "retain") == lost
    assert memory.vector.count() == 11



def test_queued_retain_lists_stored_documents():
    from app.memory.hindsight_store import HindsightVectorStore
    fake = FakeHindsight()
    store = HindsightVectorStore("http://fake", "bank", client=fake, retain_async=True)
    store.upsert(["R1"], ["text"], [{"category": "Auth"}])
    assert fake.retain_kwargs == {"retain_async": True}
    assert store.existing_ids() == {"R1"}
    store.close()
