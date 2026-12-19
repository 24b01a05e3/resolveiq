from tests.helpers import PM_SUCCESS


def _create(client, **kw):
    body = {"title": "Payment API slow", "description": "Latency high and connection pool exhausted errors",
            "service": "Payment API", "environment": "production",
            "logs": "2026-12-17T09:15:12Z ERROR [payment-api] Connection pool exhausted",
            "metrics": {"db_connection_utilization_percent": 97, "api_latency_ms": 7000}, **kw}
    return client.post("/api/incidents", json=body)


def test_create_and_get_incident(client):
    r = _create(client)
    assert r.status_code == 201
    inc = r.json()["incident"]
    assert inc["status"] == "RECEIVED" and inc["reference"].startswith("INC-")
    g = client.get(f"/api/incidents/{inc['reference']}")
    assert g.status_code == 200 and len(g.json()["evidence"]) == 4


def test_invalid_requests(client):
    assert _create(client, title="x").status_code == 422
    assert _create(client, environment="mars").status_code == 422
    assert _create(client, metrics="bad").status_code == 422
    assert client.get("/api/incidents/does-not-exist").status_code == 404


def test_upload_validation_and_duplicates(client):
    iid = _create(client).json()["incident"]["id"]
    ok = client.post(f"/api/incidents/{iid}/logs", files={"file": ("app.log", b"ERROR [db] too many connections\n")})
    assert ok.status_code == 201
    dup = client.post(f"/api/incidents/{iid}/logs", files={"file": ("again.log", b"ERROR [db] too many connections\n")})
    assert dup.status_code == 409
    assert client.post(f"/api/incidents/{iid}/logs", files={"file": ("x.exe", b"MZ")}).status_code == 422
    assert client.post(f"/api/incidents/{iid}/logs", files={"file": ("a.json", b"{oops")}).status_code == 422
    m = client.post(f"/api/incidents/{iid}/metrics", json={"cpu_utilization_percent": 40})
    assert m.status_code == 200


def test_end_to_end_via_api(client):
    rep = client.post("/api/incidents/demo/payment_api_degradation?fault_injection=true").json()
    iid = rep["incident"]["id"]
    assert rep["incident"]["status"] == "AWAITING_APPROVAL" and rep["correction_attempts"] == 1
    assert client.post(f"/api/incidents/{iid}/logs", files={"file": ("late.log", b"x")}).status_code == 409
    assert client.get(f"/api/incidents/{iid}/validation").json()[0]["outcome"] == "REJECTED"
    a = client.post(f"/api/incidents/{iid}/remediation/approve",
                    json={"recommendation_id": "REC-RB-DB-001", "approver": "alice.sre"}).json()
    assert client.post(f"/api/remediation/{a['id']}/verify").status_code == 409  # not executed yet
    assert client.post(f"/api/remediation/{a['id']}/execute").json()["status"] == "EXECUTED"
    assert client.post(f"/api/remediation/{a['id']}/verify").json()["status"] == "VERIFIED_SUCCESS"
    pm = client.post(f"/api/incidents/{iid}/postmortem", json=PM_SUCCESS)
    assert pm.status_code == 201
    assert client.get(f"/api/incidents/{iid}/postmortem").status_code == 200
    hist = client.get(f"/api/incidents/{iid}/history").json()
    assert hist["workflow"]["current_state"] == "RESOLVED"
    assert len(hist["agents"]) == 6  # A1, A2, then A3 and A4 twice (one correction)
    sim = client.get(f"/api/memory/similar/{iid}")
    assert sim.status_code == 200


def test_dashboard_and_memory_endpoints(client):
    client.post("/api/incidents/demo/payment_api_degradation")
    ov = client.get("/api/dashboard/overview").json()
    assert ov["total_incidents"] == 1 and ov["verified_success_rate"] is not None
    assert client.get("/api/dashboard/categories").json()[0]["category"] == "Database"
    assert client.get("/api/dashboard/service-health").json()[0]["service"] == "Payment API"
    assert client.get("/api/memory/stats").json()["total_records"] >= 11
    res = client.get("/api/memory/resolutions").json()
    rid = next(r["id"] for r in res if r["incident_ref"] == "INC-103")
    patch = client.patch(f"/api/memory/resolutions/{rid}",
                         json={"outcome_status": "VERIFIED_FAILURE", "reason": "late evidence", "actor": "bob"})
    assert patch.status_code == 200 and patch.json()["version"] == 2
    assert len(client.get(f"/api/memory/resolutions/{rid}/history").json()) == 2
    assert client.post("/api/memory/rebuild").json()["rebuilt"] >= 11
    assert client.get("/api/agents/provider").json()["active"] == "mock"
    assert client.get("/api/health").json()["simulation_only"] is True


def test_overview_explains_pending_and_caps_recent(client):
    for _ in range(8):
        client.post("/api/incidents/demo/payment_api_degradation")
    ov = client.get("/api/dashboard/overview").json()
    assert ov["total_incidents"] == 8 and len(ov["recent_incidents"]) == 6
    assert ov["pending_incidents"] == 8 and ov["pending_breakdown"]["awaiting_approval"] == 8
    assert ov["critical_pending"] <= ov["critical_incidents"]
    assert ov["verified_successes"] <= ov["verified_outcomes"]


def test_agent_impact_metrics_from_a_resolved_incident(client):
    empty = client.get("/api/dashboard/impact").json()
    assert empty["speed"]["incidents_compared"] == 0 and empty["intelligence"]["memory_match"]["percent"] is None
    rep = client.post("/api/incidents/demo/payment_api_degradation").json()
    iid = rep["incident"]["id"]
    a = client.post(f"/api/incidents/{iid}/remediation/approve",
                    json={"recommendation_id": "REC-RB-DB-001", "approver": "alice.sre"}).json()
    client.post(f"/api/remediation/{a['id']}/execute")
    assert client.post(f"/api/remediation/{a['id']}/verify").json()["status"] == "VERIFIED_SUCCESS"
    assert client.post(f"/api/incidents/{iid}/postmortem", json=PM_SUCCESS).status_code == 201
    client.post("/api/incidents/demo/high_cpu")  # second, unresolved incident

    m = client.get("/api/dashboard/impact").json()
    sp, intel = m["speed"], m["intelligence"]
    # Seed history for pool exhaustion: INC-101 (95 min, failed) and INC-102 (18 min, success) -> 56.5 before.
    assert sp["incidents_compared"] == 1 and sp["before_minutes"] == 56.5 and sp["now_minutes"] == 12
    assert sp["time_saved_minutes"] == 44.5 and sp["faster_percent"] == 79
    assert sp["cost_saved_inr"] == round(44.5 * sp["cost_per_minute_inr"])
    assert sp["by_category"][0]["category"] == "Database"
    assert intel["memory_match"] == {"matched": 2, "analysed": 2, "percent": 100}
    # restart_app_service failed in INC-101 for this root cause and was not repeated.
    assert intel["failed_fixes_avoided"]["count"] == 1
    assert intel["failed_fixes_avoided"]["examples"][0]["failed_in"] == "INC-101"
    assert intel["first_fix_success"] == {"first_fix": 1, "resolved": 1, "percent": 100}
    assert intel["root_cause_accuracy"] == {"correct": 1, "postmortems": 1, "percent": 100}
    assert m["sla"]["breached"] == 0 and m["sla"]["breach_percent"] == 0
    assert {p["priority"]: p["count"] for p in m["priorities"]}["P1"] >= 1
    ov = client.get("/api/dashboard/overview").json()
    assert all(r["memory_matched"] is True for r in ov["recent_incidents"])


def test_avg_time_to_resolve_uses_postmortem_recovery_time(client):
    rep = client.post("/api/incidents/demo/payment_api_degradation").json()
    iid = rep["incident"]["id"]
    a = client.post(f"/api/incidents/{iid}/remediation/approve",
                    json={"recommendation_id": "REC-RB-DB-001", "approver": "alice.sre"}).json()
    client.post(f"/api/remediation/{a['id']}/execute")
    client.post(f"/api/remediation/{a['id']}/verify")
    client.post(f"/api/incidents/{iid}/postmortem", json=PM_SUCCESS)
    assert client.get("/api/dashboard/overview").json()["avg_resolution_minutes"] == 12


def _run_fix(client, iid, rec_id):
    a = client.post(f"/api/incidents/{iid}/remediation/approve",
                    json={"recommendation_id": rec_id, "approver": "alice.sre"}).json()
    client.post(f"/api/remediation/{a['id']}/execute")
    return client.post(f"/api/remediation/{a['id']}/verify").json()["status"]


def test_failed_attempt_is_learned_and_ranked_lower_next_time(client):
    first = client.post("/api/incidents/demo/payment_api_degradation").json()
    iid, ref = first["incident"]["id"], first["incident"]["reference"]
    before = {r["action_key"]: r for r in first["recommendations"]}
    # The engineer tries the 2nd recommendation first: it fails, then the 1st one works.
    assert _run_fix(client, iid, "REC-RB-DB-003") == "VERIFIED_FAILURE"
    assert _run_fix(client, iid, "REC-RB-DB-001") == "VERIFIED_SUCCESS"
    out = client.post(f"/api/incidents/{iid}/postmortem", json=PM_SUCCESS).json()
    assert [f["action_key"] for f in out["failed_attempts_learned"]] == ["kill_long_running_queries"]

    repeat = client.post("/api/incidents/demo/payment_api_degradation").json()
    recs = {r["action_key"]: r for r in repeat["recommendations"]}
    kill = recs["kill_long_running_queries"]
    assert kill["score"] < before["kill_long_running_queries"]["score"]
    assert kill["rank"] == max(r["rank"] for r in recs.values() if r["kind"] == "remediation")
    assert ref in kill["historical_refs"] and kill["claimed_historical_outcomes"][ref] == "VERIFIED_FAILURE"
    assert kill["status"] == "VALIDATED" and "verified failure in " + ref in kill["ranking_summary"]
    assert recs["increase_db_pool"]["rank"] == 1 and ref in recs["increase_db_pool"]["historical_refs"]


def test_backfill_learns_failed_attempts_from_older_postmortems(client, db, memory):
    from app.models import HistoricalResolution, MemoryFeedback
    from app.services.postmortem import backfill_failed_attempts
    rep = client.post("/api/incidents/demo/payment_api_degradation").json()
    iid = rep["incident"]["id"]
    _run_fix(client, iid, "REC-RB-DB-003")
    _run_fix(client, iid, "REC-RB-DB-001")
    client.post(f"/api/incidents/{iid}/postmortem", json=PM_SUCCESS)
    # Simulate a post-mortem saved before failed attempts were learned.
    old = db.query(HistoricalResolution).filter_by(source_incident_id=iid, action_key="kill_long_running_queries").one()
    db.query(MemoryFeedback).filter_by(historical_resolution_id=old.id).delete()
    db.delete(old)
    db.commit()
    assert backfill_failed_attempts(db, memory) == 1
    assert backfill_failed_attempts(db, memory) == 0  # safe to run on every start
