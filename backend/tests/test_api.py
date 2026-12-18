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
