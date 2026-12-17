import pytest

from app import database
from app.memory.service import DuplicateMemoryError, MemoryService
from app.memory.vector_store import HashingEmbedder, LocalVectorStore
from app.models import HistoricalResolution, MemoryFeedback, SystemEvent
from app.schemas import MemoryQuery, OutcomeStatus, RootCauseHypothesis

POOL = RootCauseHypothesis(cause_key="db_connection_pool_exhaustion", cause="Database connection pool exhaustion",
                           evidence_refs=["LOG-001"], confidence=0.85, explanation="x")


def _q(**kw):
    base = dict(incident_id="new", description="Payment API latency 8s, connection pool exhausted, HTTP 500",
                category="Database", service="Payment API", environment="production", root_causes=[POOL])
    return MemoryQuery(**{**base, **kw})


def _rec(**kw):
    base = dict(incident_ref="INC-900", title="t", description="Payment API pool exhausted again", category="Database",
                service="Payment API", environment="production", root_cause_key="db_connection_pool_exhaustion",
                root_cause="Database connection pool exhaustion", solution_title="Restart",
                action_key="restart_app_service", outcome_status="VERIFIED_FAILURE", recovery_time_minutes=40,
                evidence_summary="x", source="postmortem")
    return {**base, **kw}


def test_semantic_retrieval_ranks_relevant_first(db, memory):
    out = memory.retrieve(db, _q())
    assert out.retrieval_mode == "semantic+structured" and not out.degraded
    assert out.similar_incidents[0].root_cause_key == "db_connection_pool_exhaustion"
    assert {"INC-101", "INC-102"} <= {s.incident_ref for s in out.similar_incidents}


def test_structured_fallback_when_vector_store_fails(db, memory):
    class Broken(LocalVectorStore):
        def query(self, *a, **k):
            raise RuntimeError("chroma down")
    memory.vector = Broken(memory.vector.path.parent, HashingEmbedder())
    out = memory.retrieve(db, _q())
    assert out.retrieval_mode == "structured_only" and out.degraded
    assert {"INC-101", "INC-102"} <= {s.incident_ref for s in out.similar_incidents}
    assert db.query(SystemEvent).filter_by(level="DEGRADED").count() >= 1


def test_vector_disabled_still_works(db):
    m = MemoryService(None, auto_build=False)
    out = m.retrieve(db, _q())
    assert out.retrieval_mode == "structured_only" and out.similar_incidents


def test_duplicate_prevention(db, memory):
    memory.add_resolution(db, **_rec())
    with pytest.raises(DuplicateMemoryError):
        memory.add_resolution(db, **_rec())
    assert memory.vector.count() == db.query(HistoricalResolution).count()  # no duplicate vectors


def test_failed_outcome_learning_demotes_action(db, memory):
    before = memory.retrieve(db, _q()).action_stats["restart_app_service"].weighted_outcome_score
    memory.add_resolution(db, **_rec())
    after = memory.retrieve(db, _q()).action_stats["restart_app_service"].weighted_outcome_score
    assert after < before < 0


def test_successful_outcome_learning_promotes_action(db, memory):
    before = memory.retrieve(db, _q()).action_stats["increase_db_pool"].weighted_outcome_score
    memory.add_resolution(db, **_rec(incident_ref="INC-901", action_key="increase_db_pool",
                                     outcome_status="VERIFIED_SUCCESS"))
    after = memory.retrieve(db, _q()).action_stats["increase_db_pool"]
    assert after.weighted_outcome_score > before > 0
    assert "INC-901" in after.success_refs


def test_unverified_outcome_never_counts(db, memory):
    memory.add_resolution(db, **_rec(incident_ref="INC-902", action_key="increase_db_pool",
                                     outcome_status="UNVERIFIED"))
    st = memory.retrieve(db, _q()).action_stats["increase_db_pool"]
    assert "INC-902" in st.unverified_refs and "INC-902" not in st.success_refs


def test_memory_correction_with_version_history(db, memory):
    rec = db.query(HistoricalResolution).filter_by(incident_ref="INC-103").one()
    memory.correct(db, rec.id, outcome_status=OutcomeStatus.VERIFIED_SUCCESS, reason="confirmed late", actor="bob")
    assert rec.version == 2 and rec.verified_by == "bob" and rec.verified_at is not None
    hist = db.query(MemoryFeedback).filter_by(historical_resolution_id=rec.id).order_by(MemoryFeedback.version).all()
    assert [h.action for h in hist] == ["CREATED", "CORRECTED"]
    assert hist[1].previous_values == {"outcome_status": "UNVERIFIED"}
    memory.correct(db, rec.id, is_active=False, reason="bad record", actor="bob")
    assert "INC-103" not in {s.incident_ref for s in memory.retrieve(db, _q()).similar_incidents}


def test_rebuild_vector_index_from_sqlite(db, memory):
    memory.vector.reset()
    assert memory.vector.count() == 0
    out = memory.rebuild_index(db)
    assert out["rebuilt"] == db.query(HistoricalResolution).filter_by(is_active=True).count() == memory.vector.count()


def test_persistence_across_restart(env):
    with database.session_scope() as db:
        env["memory"].add_resolution(db, **_rec(incident_ref="INC-903", action_key="increase_db_pool",
                                                outcome_status="VERIFIED_SUCCESS"))
    # Simulate an application restart: new engine, new memory service, same files on disk.
    database.configure_database(env["db_url"])
    fresh = MemoryService(LocalVectorStore(env["tmp"] / "vec", HashingEmbedder()))
    with database.session_scope() as db:
        out = fresh.retrieve(db, _q())
        assert "INC-903" in out.action_stats["increase_db_pool"].success_refs
        assert fresh.vector.count() == db.query(HistoricalResolution).count()
