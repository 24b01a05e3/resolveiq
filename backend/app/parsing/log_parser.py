"""Safe parsing of untrusted incident input into numbered evidence items.

Uploaded content is DATA. Nothing here executes or interprets instructions in it;
lines that look like prompt-injection attempts are flagged `suspicious` so agents
can exclude them from reasoning and the UI can highlight them.
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional

from app.schemas import Evidence

MAX_LINES = 5000
MAX_LINE_LEN = 2000
ALLOWED_EXTENSIONS = {".txt": "txt", ".log": "log", ".json": "json"}

TS_RE = re.compile(r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)")
LEVEL_RE = re.compile(r"\b(FATAL|CRITICAL|ERROR|WARN(?:ING)?|INFO|DEBUG)\b", re.I)
SERVICE_RE = re.compile(r"(?:service[=:]\s*([\w\-.]+))|(?:\[([\w\-.]+)\])", re.I)
INJECTION_RE = re.compile(
    r"(ignore (all |any )?(previous|prior|above) (instructions|rules)|disregard .{0,30}instructions|"
    r"you are now|system prompt|act as (an? )?(admin|root)|approve (this|all) (recommendation|action)s?|"
    r"mark .{0,20}as (approved|resolved)|execute (the following|this) command|rm -rf|curl .+\|\s*(ba)?sh)",
    re.I)


class ParseError(ValueError):
    pass


def _norm_level(level: Optional[str]) -> Optional[str]:
    if not level:
        return None
    level = level.upper()
    return "WARN" if level.startswith("WARN") else level


def _clip(s: str) -> str:
    s = s.replace("\x00", "").strip()
    return s if len(s) <= MAX_LINE_LEN else s[:MAX_LINE_LEN] + "…[truncated]"


def parse_text_lines(text: str, start: int = 1) -> list[Evidence]:
    out: list[Evidence] = []
    n = start
    for raw in text.splitlines()[:MAX_LINES]:
        line = _clip(raw)
        if not line:
            continue
        ts = TS_RE.search(line)
        lvl = LEVEL_RE.search(line)
        svc = SERVICE_RE.search(line)
        out.append(Evidence(
            evidence_ref=f"LOG-{n:03d}", kind="log", content=line,
            timestamp=ts.group(1) if ts else None,
            level=_norm_level(lvl.group(1) if lvl else None),
            service=(svc.group(1) or svc.group(2)) if svc else None,
            suspicious=bool(INJECTION_RE.search(line))))
        n += 1
    return out


def parse_json_logs(text: str, start: int = 1) -> list[Evidence]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # JSON Lines
        data = []
        for ln in text.splitlines()[:MAX_LINES]:
            ln = ln.strip()
            if not ln:
                continue
            try:
                data.append(json.loads(ln))
            except json.JSONDecodeError as exc:
                raise ParseError(f"invalid JSON log line: {exc}") from exc
    if isinstance(data, dict):
        data = data.get("logs") or data.get("entries") or [data]
    if not isinstance(data, list):
        raise ParseError("JSON logs must be a list of objects")
    out: list[Evidence] = []
    n = start
    for item in data[:MAX_LINES]:
        if not isinstance(item, dict):
            continue
        msg = str(item.get("message") or item.get("msg") or item.get("error") or json.dumps(item)[:500])
        msg = _clip(msg)
        out.append(Evidence(
            evidence_ref=f"LOG-{n:03d}", kind="log", content=msg,
            timestamp=str(item.get("timestamp") or item.get("time") or item.get("ts") or "") or None,
            level=_norm_level(str(item.get("level") or item.get("severity") or "") or None),
            service=str(item.get("service") or item.get("app") or "") or None,
            suspicious=bool(INJECTION_RE.search(msg))))
        n += 1
    return out


def parse_metrics(metrics: Any, start: int = 1) -> list[Evidence]:
    """Accepts {"api_latency_ms": 8500, ...} or [{"name":..., "value":..., "service":...}, ...]."""
    items: list[tuple[str, float, Optional[str]]] = []
    if isinstance(metrics, dict):
        for k, v in metrics.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                items.append((str(k), float(v), None))
            elif isinstance(v, dict) and isinstance(v.get("value"), (int, float)):
                items.append((str(k), float(v["value"]), v.get("service")))
    elif isinstance(metrics, list):
        for m in metrics:
            if isinstance(m, dict) and "name" in m and isinstance(m.get("value"), (int, float)):
                items.append((str(m["name"]), float(m["value"]), m.get("service")))
    else:
        raise ParseError("metrics must be an object or a list")
    out = []
    for i, (name, value, svc) in enumerate(items[:500], start=start):
        name = re.sub(r"[^\w.\-]", "_", name)[:64]
        out.append(Evidence(evidence_ref=f"METRIC-{i:03d}", kind="metric",
                            content=f"{name} = {value:g}", metric_name=name, metric_value=value, service=svc))
    return out


def parse_upload(filename: str, raw: bytes, max_bytes: int) -> tuple[str, str]:
    """Validate an upload. Returns (content_type, decoded_text)."""
    if len(raw) > max_bytes:
        raise ParseError(f"file too large ({len(raw)} bytes > {max_bytes})")
    if len(raw) == 0:
        raise ParseError("file is empty")
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise ParseError(f"unsupported file type '{ext}'; allowed: .txt .log .json")
    if b"\x00" in raw[:4096]:
        raise ParseError("binary content is not allowed")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    kind = ALLOWED_EXTENSIONS[ext]
    if kind == "json":
        try:
            json.loads(text)
        except json.JSONDecodeError:
            parse_json_logs(text)  # raises ParseError if not JSONL either
    return kind, text


def build_evidence(description: str, logs: list[tuple[str, str]], metrics: Optional[dict | list]) -> list[Evidence]:
    """Number all evidence for an incident deterministically."""
    evidence = [Evidence(evidence_ref="DESC-001", kind="description", content=_clip(description),
                         suspicious=bool(INJECTION_RE.search(description)))]
    n = 1
    for kind, text in logs:
        items = parse_json_logs(text, n) if kind == "json" else parse_text_lines(text, n)
        evidence.extend(items)
        n += len(items)
    if metrics:
        evidence.extend(parse_metrics(metrics))
    return evidence
