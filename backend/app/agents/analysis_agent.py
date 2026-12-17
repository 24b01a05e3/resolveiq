"""Agent 1 - Incident Analysis Agent: evidence-grounded investigation."""
from __future__ import annotations

from collections import Counter

from sqlalchemy.orm import Session

from app.agents.base import BaseAgent
from app.agents.knowledge import ABNORMAL_RULES, CATEGORY_KEYWORDS, SIGNATURES
from app.llm.providers import LLMError, extract_json, wrap_untrusted
from app.schemas import CATEGORIES, SEVERITIES, AnalysisInput, AnalysisOutput, Observation, RootCauseHypothesis

ERROR_LEVELS = {"ERROR", "FATAL", "CRITICAL"}


class IncidentAnalysisAgent(BaseAgent[AnalysisInput, AnalysisOutput]):
    name = "incident_analysis"
    task = "Analyse incident evidence, classify, and form root-cause hypotheses"

    def summarize_input(self, d: AnalysisInput) -> str:
        kinds = Counter(e.kind for e in d.evidence)
        return f"{d.title} | service={d.service} env={d.environment} | evidence={dict(kinds)}"

    def summarize_output(self, o: AnalysisOutput) -> str:
        top = o.possible_root_causes[0] if o.possible_root_causes else None
        return (f"type={o.incident_type} severity={o.severity} hypotheses={len(o.possible_root_causes)}"
                + (f" top='{top.cause}' ({top.confidence:.2f})" if top else ""))

    def execute(self, d: AnalysisInput, db: Session) -> AnalysisOutput:
        # Suspicious (prompt-injection-like) content is excluded from reasoning entirely.
        suspicious = [e.evidence_ref for e in d.evidence if e.suspicious]
        ev = [e for e in d.evidence if not e.suspicious]
        logs = [e for e in ev if e.kind == "log"]
        metrics = [e for e in ev if e.kind == "metric"]
        text_items = [e for e in ev if e.kind in ("log", "description")]

        observations, patterns = self._observations(logs, metrics)
        hypotheses = self._hypotheses(text_items, metrics)
        hypotheses += self._llm_hypotheses(d, ev, {h.cause_key for h in hypotheses})
        hypotheses.sort(key=lambda h: h.confidence, reverse=True)

        category = self._category(d, hypotheses)
        severity = self._severity(d.reported_severity, logs, observations)
        services = sorted({d.service, *[e.service for e in ev if e.service]})

        if hypotheses:
            conf = hypotheses[0].confidence
            conf_expl = (f"Top hypothesis '{hypotheses[0].cause}' supported by "
                         f"{len(hypotheses[0].evidence_refs)} evidence item(s): {hypotheses[0].explanation}")
        else:
            conf = 0.2
            conf_expl = "No known failure signature matched the evidence; additional diagnostics are required."
        if suspicious:
            patterns.append(f"{len(suspicious)} evidence item(s) contain instruction-like text and were "
                            f"quarantined from analysis: {', '.join(suspicious)}")

        summary = self._narrative(d, category, hypotheses)
        return AnalysisOutput(
            incident_type=category, severity=severity, affected_services=services,
            observations=observations, possible_root_causes=hypotheses, abnormal_patterns=patterns,
            confidence=round(conf, 2), confidence_explanation=conf_expl,
            suspicious_content_refs=suspicious, summary=summary)

    # ------------------------------------------------------------------ facts
    @staticmethod
    def _observations(logs, metrics):
        obs: list[Observation] = []
        patterns: list[str] = []
        for label, rule in ABNORMAL_RULES:
            for m in metrics:
                if rule.matches(m):
                    obs.append(Observation(claim=f"{label}: {m.metric_name} = {m.metric_value:g}",
                                           evidence_refs=[m.evidence_ref]))
        errors = [e for e in logs if e.level in ERROR_LEVELS]
        if errors:
            obs.append(Observation(claim=f"{len(errors)} error-level log entries were recorded",
                                   evidence_refs=[e.evidence_ref for e in errors[:10]]))
            msgs = Counter(e.content.split(" - ")[-1][:80] for e in errors)
            for msg, n in msgs.most_common(3):
                if n > 1:
                    patterns.append(f"Repeated error ({n}x): {msg}")
            ts = sorted(e.timestamp for e in errors if e.timestamp)
            if len(ts) >= 2:
                patterns.append(f"Error burst between {ts[0]} and {ts[-1]}")
        return obs, patterns

    # ------------------------------------------------------------------ hypotheses
    @staticmethod
    def _hypotheses(text_items, metrics) -> list[RootCauseHypothesis]:
        out = []
        for sig in SIGNATURES:
            log_refs = [e.evidence_ref for e in text_items if sig.log_match(e.content)]
            metric_refs = [m.evidence_ref for m in metrics for r in sig.metric_rules if r.matches(m)]
            contra = [m for m in metrics for r in sig.contradicting_rules if r.matches(m)]
            if not log_refs and not metric_refs:
                continue
            conf = 0.3 + min(0.3, 0.15 * len(log_refs)) + min(0.4, 0.25 * len(metric_refs))
            parts = []
            if log_refs:
                parts.append(f"{len(log_refs)} log/description entries match the '{sig.cause}' signature")
            if metric_refs:
                parts.append(f"metrics {', '.join(metric_refs)} exceed the signature threshold")
            if contra:
                conf -= 0.3
                parts.append(f"contradicted by {', '.join(c.evidence_ref for c in contra)} "
                             f"({', '.join(c.content for c in contra)})")
            if not metric_refs:
                parts.append("no corroborating metric")
            conf = max(0.05, min(0.95, conf))
            out.append(RootCauseHypothesis(
                cause_key=sig.key, cause=sig.cause, evidence_refs=log_refs[:10] + metric_refs,
                confidence=round(conf, 2), explanation="; ".join(parts) + ". Status: hypothesis, not confirmed."))
        return out

    def _llm_hypotheses(self, d: AnalysisInput, ev, existing: set[str]) -> list[RootCauseHypothesis]:
        """Optional LLM supplement. Accepted only if it cites evidence that really exists."""
        if self.llm.is_mock:
            return []
        valid_refs = {e.evidence_ref for e in ev}
        body = "\n".join(f"{e.evidence_ref}: {e.content}" for e in ev[:200])
        prompt = ("RESPOND_JSON. Suggest at most 2 additional root-cause hypotheses for this incident as "
                  '{"hypotheses":[{"cause":str,"evidence_refs":[str],"explanation":str}]}. '
                  "Only cite evidence IDs that appear below.\n" + wrap_untrusted(body))
        try:
            data = extract_json(self.llm.complete(prompt, max_tokens=800)) or {}
        except LLMError as exc:
            self.log.warning("LLM supplement skipped: %s", exc)
            return []
        out = []
        for h in (data.get("hypotheses") or [])[:2]:
            refs = [r for r in h.get("evidence_refs", []) if r in valid_refs]
            if not refs or not h.get("cause"):
                continue  # unsupported LLM claims are discarded
            key = "llm_" + "_".join(str(h["cause"]).lower().split())[:40]
            if key in existing:
                continue
            out.append(RootCauseHypothesis(cause_key=key, cause=str(h["cause"])[:200], evidence_refs=refs,
                                           confidence=0.35, source="llm",
                                           explanation=f"LLM-suggested hypothesis: {str(h.get('explanation',''))[:300]}"))
        return out

    # ------------------------------------------------------------------ classification
    @staticmethod
    def _category(d: AnalysisInput, hypotheses) -> str:
        sig_cat = {s.key: s.category for s in SIGNATURES}
        if hypotheses and hypotheses[0].cause_key in sig_cat:
            return sig_cat[hypotheses[0].cause_key]
        text = f"{d.title} {d.description}".lower()
        scores = {c: sum(text.count(k) for k in kws) for c, kws in CATEGORY_KEYWORDS.items()}
        best = max(scores, key=scores.get)
        return best if scores[best] > 0 else "Application"

    @staticmethod
    def _severity(reported, logs, observations) -> str:
        fatal = any(e.level in ("FATAL", "CRITICAL") for e in logs)
        abnormal = sum(1 for o in observations if "=" in o.claim)
        errors = sum(1 for e in logs if e.level in ERROR_LEVELS)
        if fatal or abnormal >= 3:
            derived = "Critical"
        elif abnormal >= 2 or errors >= 3:
            derived = "High"
        elif abnormal or errors:
            derived = "Medium"
        else:
            derived = "Low"
        if reported in SEVERITIES and SEVERITIES.index(reported) > SEVERITIES.index(derived):
            return reported
        return derived

    def _narrative(self, d: AnalysisInput, category: str, hypotheses) -> str:
        base = (f"{category} incident on {d.service} ({d.environment}). "
                + (f"Leading hypothesis: {hypotheses[0].cause} (confidence {hypotheses[0].confidence:.2f})."
                   if hypotheses else "No confirmed signature; diagnostics recommended."))
        if self.llm.is_mock:
            return base
        try:
            extra = self.llm.complete(
                "Write a 2-sentence incident summary for an on-call engineer based only on these facts:\n"
                + base, max_tokens=200)
            return f"{base} {extra.strip()[:600]}"
        except LLMError:
            return base


assert set(CATEGORY_KEYWORDS) == set(CATEGORIES)
