"""Allowlisted SIMULATED action registry.

Only actions listed here can ever be 'executed', and execution only mutates
simulated metrics in the database. No shell commands, no network calls, no
production systems are touched.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SimulatedAction:
    key: str
    name: str
    description: str
    resolves: tuple[str, ...]          # root-cause keys this action genuinely fixes in simulation
    mitigates: tuple[str, ...] = ()    # temporary relief only (relapses -> verification fails)
    destructive: bool = False
    read_only: bool = False
    duration_steps: tuple[str, ...] = field(default_factory=tuple)


ACTIONS: dict[str, SimulatedAction] = {a.key: a for a in [
    SimulatedAction("increase_db_pool", "Increase DB connection pool (within approved limits)",
                    "Raise max pool size up to the approved ceiling and recycle idle connections.",
                    resolves=("db_connection_pool_exhaustion",),
                    duration_steps=("Validate approved pool ceiling", "Apply new pool size (simulated)",
                                    "Recycle idle connections (simulated)")),
    SimulatedAction("restart_app_service", "Restart application service",
                    "Rolling restart of the service instances.",
                    resolves=("memory_leak",), mitigates=("db_connection_pool_exhaustion", "application_bug_deploy"),
                    duration_steps=("Drain instance 1 (simulated)", "Restart instance 1 (simulated)",
                                    "Restart remaining instances (simulated)")),
    SimulatedAction("kill_long_running_queries", "Terminate long-running queries",
                    "Cancel queries exceeding the approved runtime threshold.",
                    resolves=("slow_database_queries",), mitigates=("db_connection_pool_exhaustion",),
                    duration_steps=("Identify queries > threshold (simulated)", "Cancel queries (simulated)")),
    SimulatedAction("enable_circuit_breaker", "Enable circuit breaker and tune upstream timeout",
                    "Fail fast on the degraded upstream and serve fallback responses.",
                    resolves=("upstream_api_timeout",),
                    duration_steps=("Enable breaker (simulated)", "Apply timeout config (simulated)")),
    SimulatedAction("scale_out_service", "Scale out service horizontally",
                    "Add instances within the approved autoscaling limit.",
                    resolves=("cpu_saturation",),
                    duration_steps=("Request capacity (simulated)", "Register new instances (simulated)")),
    SimulatedAction("failover_network_route", "Fail over to secondary network route",
                    "Shift traffic to the healthy secondary path.",
                    resolves=("network_connectivity_failure",),
                    duration_steps=("Health-check secondary route (simulated)", "Shift traffic (simulated)")),
    SimulatedAction("rotate_auth_credentials", "Rotate authentication credentials",
                    "Issue new signing keys / certificates and reload consumers.",
                    resolves=("auth_token_expiry",),
                    duration_steps=("Issue credentials (simulated)", "Reload consumers (simulated)")),
    SimulatedAction("rollback_deployment", "Roll back to previous deployment",
                    "Redeploy the last known-good release.",
                    resolves=("application_bug_deploy",),
                    duration_steps=("Select last good release (simulated)", "Redeploy (simulated)")),
    SimulatedAction("collect_diagnostics", "Collect additional diagnostics (read-only)",
                    "Gather thread dumps, slow-query logs and dependency health. Changes nothing.",
                    resolves=(), read_only=True,
                    duration_steps=("Collect diagnostics bundle (simulated)",)),
]}


def get_action(key: str | None) -> SimulatedAction | None:
    return ACTIONS.get(key or "")
