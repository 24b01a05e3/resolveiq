# My Hindsight-powered incident agent kept recommending the fix that failed

At 2 a.m., the worst thing an incident tool can do is confidently suggest the exact fix that failed last time. Mine did. The failed fix sat at #2, with the same score as before, as if the failure had never happened.

The cause was one line of logic about what counts as a lesson. It changed how I think about agent memory.

## What I built

ResolveIQ is an incident-response system that remembers. You report an incident with a title, a description, raw logs and a few metrics. Four agents then work through it in a fixed order:

1. **Analysis agent.** It reads the logs and metrics, matches them against known failure signatures (connection pool exhaustion, upstream timeouts, memory leaks, expired credentials and so on), and ranks root-cause hypotheses with a confidence score and the evidence lines that support each one.
2. **Memory agent.** It asks long-term memory one question: *have we seen this before, and what actually worked?*
3. **Recommendation agent.** It builds fixes **only from approved runbooks**, never invented steps, and ranks them with a score you can see.
4. **Validation agent.** It checks every recommendation before a human sees it. Do the cited log lines exist? Do the cited past incidents exist? Does the claimed outcome match the record?

A human approves the fix. It runs, a health check verifies it, and the engineer writes a short post-mortem. **The post-mortem is the moment the system learns.**

The backend is FastAPI with SQLite as the source of truth, and the dashboard is React. Long-term memory is [Hindsight, an open-source agent memory engine](https://github.com/vectorize-io/hindsight).

![Architecture: four agents, SQLite and Hindsight](docs/screenshots/architecture.png)

## Why Hindsight, and how it sits in the stack

I didn't want a vector database pretending to be memory. Incident knowledge isn't "documents similar to this text". It's experience: *this cause, this fix, this outcome, this long to recover.* [Agent memory](https://vectorize.io/what-is-agent-memory) is a different problem from retrieval, and Hindsight is built around that difference. You **retain** experiences into a memory bank and **recall** them with a natural-language query, and it handles the extraction and ranking.

Every resolved incident becomes one memory. The interesting part is what I tag it with:

```python
def upsert(self, ids, texts, metadatas):
    for rid, text, meta in zip(ids, texts, metadatas):
        tags = [f"category:{meta.get('category')}", f"outcome:{meta.get('outcome_status')}",
                f"cause:{meta.get('root_cause_key')}"]
        self._run(self.client.aretain(
            bank_id=self.bank_id, content=text, document_id=rid, update_mode="replace",
            context="A resolved production incident and the verified outcome of the fix that was applied",
            metadata=_str_meta({"record_id": rid, **meta}), tags=tags))
```

Three details mattered:

- **`document_id` is my SQLite record id.** Hindsight answers "what is similar?", and SQLite answers "what is true?". Recall returns ids, and I load the authoritative record from SQLite. A memory engine should never be the only copy of an outcome.
- **`update_mode="replace"`.** When an engineer corrects a record, for example "that wasn't really a success", the memory is replaced, not duplicated.
- **The `context` string.** It tells Hindsight what kind of experience this is, which noticeably improved what came back for vague incident descriptions.

At recall time, the incident title, description, category and top hypotheses become the query:

```python
resp = self._run(self.client.arecall(bank_id=self.bank_id, query=text, max_tokens=4096, budget="mid"))
```

The [Hindsight docs](https://hindsight.vectorize.io/) cover the retain, recall and bank model well. I had it running locally in Docker in an afternoon.

## Memory changes the ranking, not just the explanation

Plenty of "memory" demos fetch past context and paste it into a prompt. I wanted memory to **move the ranking**, so the scoring formula is out in the open:

```python
REC_WEIGHTS = {"hypothesis_confidence": 0.40, "verified_history": 0.35,
               "runbook_fit": 0.15, "recovery_speed": 0.10}
```

35% of every fix's score comes from verified history. Successes push a fix up. Failures push it down:

```python
if s.outcome_status == OutcomeStatus.VERIFIED_SUCCESS.value:
    a["num"] += s.relevance_score; a["den"] += s.relevance_score
elif s.outcome_status == OutcomeStatus.VERIFIED_FAILURE.value:
    a["num"] -= s.relevance_score; a["den"] += s.relevance_score
else:
    a["u"].append(s.incident_ref)  # never counted as success or failure
```

That last branch is a rule I care about: **unverified outcomes never teach the system anything.** If an engineer says "it worked" but the health check disagrees, the record is stored as `UNVERIFIED` and shown, but ignored for ranking. Memory that learns from wishful thinking is worse than no memory.

## The bug: memory that only remembered the happy ending

Here is the scenario that broke it.

An orders database ran out of connections. The agents ranked three fixes:

| Rank | Fix | Score |
|---|---|---|
| #1 | Increase the connection pool | 0.79 |
| #2 | Kill long-running queries | 0.685 |
| #3 | Restart the service | 0.61 |

The on-call engineer, me, tried #2 first. The health check failed. Then I tried #1, and it worked. I wrote the post-mortem: root cause pool exhaustion, fix *increase pool*, success, 10 minutes.

A few hours later the same database ran out of connections again during a sale. The agents recalled the earlier incident and correctly put *increase pool* first. And **#2 was still "kill long-running queries" at 0.685, exactly the same score as before.** The failure was invisible.

The cause was a design decision I had made without noticing: **one incident produced one memory.** The post-mortem recorded the fix that worked, so the memory was a clean success story. The failed attempt existed only in that incident's audit log, never in long-term memory. It's like an engineer who remembers how the outage ended and forgets the hour wasted on the wrong fix.

## The fix: one incident, several lessons

A failed attempt is a lesson in its own right. Now, when a post-mortem is submitted, every fix that the health check **proved** failed during that incident is retained as its own memory:

```python
failed = db.scalars(select(RemediationAction).where(
    RemediationAction.incident_id == inc.id,
    RemediationAction.status == "VERIFIED_FAILURE",
    RemediationAction.action_key != fixed_action)).all()
for key in dict.fromkeys(a.action_key for a in failed):
    memory.add_resolution(..., action_key=key,
        outcome_status=OutcomeStatus.VERIFIED_FAILURE.value, ...)
```

Two supporting changes made this work:

- **Uniqueness moved from "one record per incident" to "one record per incident *and* action."**
- **The validation agent now matches past incidents by reference *and* action.** Before this, it looked up `INC-1012` and could get the success record when checking a claim about the failure. The validator flagged a true citation as false and stripped it. That was a good reminder that a strict validator needs data precise enough to be strict about.

I also added a catch-up step at startup that learns from failures in post-mortems written before the change, so old incidents weren't wasted.

## Before and after

Same incident, same evidence, reported again after the fix:

| Rank | Before | After |
|---|---|---|
| #1 | Increase pool: 0.79 | Increase pool: **0.83**, cites the earlier success |
| #2 | Kill queries: 0.685 | Restart service: 0.62 |
| #3 | Restart service: 0.61 | Kill queries: **0.61**, *"verified failure in INC-1012"* |

![Recommendations ranked after the failed attempt was learned](docs/screenshots/recommendations.png)

I deliberately did **not** delete the failed fix. One failure doesn't prove a runbook is wrong, because it may have failed for a reason specific to that night. The system ranks it last, shows where it failed, and leaves the decision to the engineer. Hiding options makes a tool feel smart and makes it less trustworthy.

The dashboard tracks this as a metric too. **Failed fixes avoided** counts fixes that failed before for the same root cause and were not repeated. Every number on that page is calculated from stored incidents and post-mortems, never hard-coded.

![Agent impact: resolution time, failed fixes avoided, first-fix success](docs/screenshots/agent-impact.png)

## Lessons I'd reuse

1. **Decide what a "memory" is before you store one.** My unit was "an incident". It should have been "an action and its verified outcome". Most memory bugs are modelling bugs.
2. **Learn from failures as deliberately as from successes.** If memory only records what worked, the agent will keep rediscovering what didn't.
3. **Keep a source of truth outside the memory engine.** Hindsight decides what is relevant, and SQLite decides what is true. Passing record ids between them made corrections, audits and fallbacks simple.
4. **Never let unverified outcomes train the system.** Store them, show them, and keep them out of the ranking.
5. **Build the fallback first.** Recall depends on Hindsight's LLM-backed extraction. When that is slow or rate-limited, ResolveIQ falls back to structured SQLite retrieval and the agents keep working, just with lexical similarity. The incident doesn't wait for your memory layer.

The best moment of the project wasn't a high score on a happy path. It was watching a fix that failed at 2 a.m. drop to the bottom of the list the next time, with a note that says *why*. That's what I want from agent memory: not just recall, but experience.

*Code: [ResolveIQ on GitHub](https://github.com/24b01a05e3/resolveiq). Memory: [Hindsight by Vectorize](https://github.com/vectorize-io/hindsight).*
