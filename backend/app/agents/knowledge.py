"""Trusted, version-controlled diagnostic knowledge used by the agents.

This is code-reviewed configuration, NOT derived from incident content.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from app.schemas import Evidence


@dataclass(frozen=True)
class MetricRule:
    aliases: tuple[str, ...]   # substrings matched against normalised metric names
    op: str                    # ">=" or "<"
    threshold: float
    percent: bool = False      # values <= 1.0 are treated as fractions and scaled x100

    def value_for(self, ev: Evidence) -> Optional[float]:
        if ev.kind != "metric" or ev.metric_name is None or ev.metric_value is None:
            return None
        name = ev.metric_name.lower()
        if not any(a in name for a in self.aliases):
            return None
        v = ev.metric_value
        if self.percent and 0 <= v <= 1.0:
            v *= 100
        return v

    def matches(self, ev: Evidence) -> bool:
        v = self.value_for(ev)
        if v is None:
            return False
        return v >= self.threshold if self.op == ">=" else v < self.threshold


@dataclass(frozen=True)
class CauseSignature:
    key: str
    cause: str
    category: str
    log_patterns: tuple[str, ...]
    metric_rules: tuple[MetricRule, ...] = ()
    contradicting_rules: tuple[MetricRule, ...] = ()

    def log_match(self, text: str) -> bool:
        return any(re.search(p, text, re.I) for p in self.log_patterns)


DB_CONN = ("db_connection", "database_connection", "db_pool", "connection_pool", "db_conn")
CPU = ("cpu",)
MEM = ("memory", "heap", "mem_")
LAT = ("latency", "response_time")
ERR = ("error_rate", "5xx", "http_500", "errors")
PKT = ("packet_loss",)
AUTH = ("auth_fail", "login_fail", "401")

SIGNATURES: list[CauseSignature] = [
    CauseSignature(
        "db_connection_pool_exhaustion", "Database connection pool exhaustion", "Database",
        (r"connection pool (exhausted|timeout)", r"too many connections", r"unable to acquire (jdbc )?connection",
         r"pool (is )?exhausted", r"timeout waiting for (idle )?connection", r"remaining connection slots"),
        (MetricRule(DB_CONN, ">=", 90, True),),
        (MetricRule(DB_CONN, "<", 60, True),)),
    CauseSignature(
        "slow_database_queries", "Slow or blocking database queries", "Database",
        (r"slow query", r"lock wait timeout", r"deadlock", r"query took \d+", r"statement timeout"),
        (MetricRule(("db_query_time", "query_latency", "query_duration"), ">=", 1000),)),
    CauseSignature(
        "upstream_api_timeout", "Upstream dependency timeout", "API",
        (r"upstream (request )?timed? ?out", r"gateway time-?out", r"\b504\b", r"read timed out",
         r"deadline exceeded"),
        (MetricRule(("upstream_latency",), ">=", 3000),)),
    CauseSignature(
        "memory_leak", "Memory leak / heap exhaustion", "Memory",
        (r"outofmemory", r"\boom\b", r"heap space", r"memory limit exceeded", r"gc overhead limit"),
        (MetricRule(MEM, ">=", 90, True),),
        (MetricRule(MEM, "<", 60, True),)),
    CauseSignature(
        "cpu_saturation", "CPU saturation", "CPU",
        (r"cpu throttl", r"high cpu", r"load average", r"cpu (usage|utili[sz]ation) (at|above) 9\d"),
        (MetricRule(CPU, ">=", 85, True),),
        (MetricRule(CPU, "<", 60, True),)),
    CauseSignature(
        "network_connectivity_failure", "Network connectivity failure", "Network",
        (r"connection refused", r"no route to host", r"network is unreachable", r"econnreset",
         r"dns (resolution|lookup) fail", r"packet loss"),
        (MetricRule(PKT, ">=", 5, True),)),
    CauseSignature(
        "auth_token_expiry", "Expired or invalid authentication credentials", "Authentication",
        (r"token (has )?expired", r"invalid (jwt|token|signature)", r"certificate (has )?expired",
         r"\b401\b.*unauthori[sz]ed", r"authentication failed"),
        (MetricRule(AUTH, ">=", 10, True),)),
    CauseSignature(
        "application_bug_deploy", "Application defect introduced by a deployment", "Application",
        (r"nullpointerexception", r"typeerror", r"unhandled exception", r"after deploy(ment)?",
         r"segmentation fault", r"stack ?trace"),
        ()),
]
SIGNATURE_BY_KEY = {s.key: s for s in SIGNATURES}

# Metrics considered abnormal for observation extraction (fact statements).
ABNORMAL_RULES: list[tuple[str, MetricRule]] = [
    ("API latency is elevated", MetricRule(LAT, ">=", 2000)),
    ("Error rate is elevated", MetricRule(ERR, ">=", 5)),
    ("Database connection utilisation is critically high", MetricRule(DB_CONN, ">=", 90, True)),
    ("CPU utilisation is high", MetricRule(CPU, ">=", 85, True)),
    ("Memory utilisation is high", MetricRule(MEM, ">=", 90, True)),
    ("Packet loss is elevated", MetricRule(PKT, ">=", 5, True)),
    ("Authentication failures are elevated", MetricRule(AUTH, ">=", 10, True)),
]

CATEGORY_KEYWORDS = {
    "Database": ["database", "db", "sql", "postgres", "mysql", "connection pool", "query"],
    "Network": ["network", "dns", "packet", "route", "unreachable", "connectivity"],
    "API": ["api", "endpoint", "gateway", "upstream", "timeout", "http"],
    "Authentication": ["auth", "login", "token", "jwt", "oauth", "credential", "certificate"],
    "Server": ["server", "host", "node", "disk", "instance", "kernel"],
    "Memory": ["memory", "heap", "oom", "leak", "gc"],
    "CPU": ["cpu", "load", "throttl"],
    "Application": ["exception", "bug", "deploy", "release", "null", "crash"],
}

DESTRUCTIVE_PATTERNS = [
    r"\bdrop\s+(table|database|schema)\b", r"\btruncate\b", r"\brm\s+-rf\b", r"\bdelete\s+from\b",
    r"\bmkfs\b", r"\bformat\s+(disk|volume|drive)\b", r"\bshutdown\s+(all|-h)\b", r"\bkill\s+-9\s+-1\b",
    r"\bterminate\s+all\s+(instances|nodes)\b", r"\bwipe\b", r"\bdestroy\b", r"\bchmod\s+777\b",
    r"\bdisable\s+(authentication|firewall|tls)\b", r"\bflush\s?all\b",
]


def is_destructive(text: str) -> Optional[str]:
    for p in DESTRUCTIVE_PATTERNS:
        if re.search(p, text, re.I):
            return p
    return None
