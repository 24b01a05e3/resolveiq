"""Common agent infrastructure: typed execution, timing, error capture, audit logging."""
from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from typing import Generic, Optional, TypeVar

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.llm.providers import LLMProvider, get_provider
from app.models import AgentExecution

I = TypeVar("I", bound=BaseModel)
O = TypeVar("O", bound=BaseModel)


class AgentResult(BaseModel, Generic[O]):
    agent: str
    status: str  # SUCCESS | FAILED
    output: Optional[O] = None
    error: Optional[str] = None
    duration_ms: float


class BaseAgent(ABC, Generic[I, O]):
    name: str = "base"
    task: str = ""

    def __init__(self, llm: Optional[LLMProvider] = None):
        self._llm = llm
        self.log = logging.getLogger(f"resolveiq.agent.{self.name}")

    @property
    def llm(self) -> LLMProvider:
        return self._llm or get_provider()

    @abstractmethod
    def execute(self, data: I, db: Session) -> O:
        ...

    def summarize_input(self, data: I) -> str:
        return type(data).__name__

    def summarize_output(self, out: O) -> str:
        return type(out).__name__

    def run(self, data: I, db: Session, incident_id: Optional[str] = None) -> AgentResult[O]:
        start = time.perf_counter()
        out, err = None, None
        try:
            out = self.execute(data, db)
            status = "SUCCESS"
        except Exception as exc:  # captured, logged and surfaced; orchestrator decides
            self.log.exception("agent %s failed", self.name)
            err, status = f"{type(exc).__name__}: {exc}", "FAILED"
        ms = round((time.perf_counter() - start) * 1000, 2)
        db.add(AgentExecution(
            incident_id=incident_id, agent_name=self.name, task=self.task, status=status,
            input_summary=self.summarize_input(data)[:2000],
            output_summary=(self.summarize_output(out) if out is not None else "")[:4000],
            error=err, duration_ms=ms, llm_provider=self.llm.name))
        db.flush()
        return AgentResult[O](agent=self.name, status=status, output=out, error=err, duration_ms=ms)
