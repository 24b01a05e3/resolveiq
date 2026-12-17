from app.remediation.simulator import _healthy, health_check


def test_auth_metrics_normalise_to_healthy():
    pre = {"login_failure_rate_percent": 78, "http_401_per_min": 950}
    post = {k: _healthy(k, v) for k, v in pre.items()}
    assert health_check(post)["healthy"], post
