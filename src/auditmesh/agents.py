"""Three agents, one shared memory.

Coordinator drafts and decides. LogicReviewer checks internal consistency
(arithmetic, duplicates, rule conflicts). InfoReviewer checks evidence
coverage and freshness. The two reviewers are deterministic here so the loop is testable
offline; auditmesh.llm wraps them with live DeepSeek (logic) and Doubao
(info) adapters behind the same interface: review(case, recalled) -> Review.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .memory import MemoryRecord, MemoryStore


@dataclass
class Case:
    case_id: str
    claim: str
    amount: float
    vendor: str
    invoice_no: str
    evidence: list[str] = field(default_factory=list)


@dataclass
class Review:
    agent: str
    verdict: str  # pass | flag
    notes: list[str] = field(default_factory=list)


class LogicReviewer:
    name = "logic-reviewer"  # DeepSeek-backed in production

    def review(self, case: Case, recalled: list[MemoryRecord]) -> Review:
        notes, verdict = [], "pass"
        if case.amount <= 0:
            verdict = "flag"
            notes.append("amount must be positive")
        for r in recalled:
            if case.invoice_no and case.invoice_no in r.body and r.kind == "decision":
                verdict = "flag"
                notes.append(f"invoice {case.invoice_no} already decided in record {r.id}: duplicate")
            if r.kind == "correction" and case.vendor.lower() in r.body.lower():
                notes.append(f"applying correction {r.id}: {r.title}")
                if "reject" in r.body.lower():
                    verdict = "flag"
        if not notes:
            notes.append("arithmetic and duplicate checks passed")
        return Review(self.name, verdict, notes)


class InfoReviewer:
    name = "info-reviewer"  # Doubao-backed in production

    def review(self, case: Case, recalled: list[MemoryRecord]) -> Review:
        notes, verdict = [], "pass"
        if len(case.evidence) < 2:
            verdict = "flag"
            notes.append("fewer than two evidence items attached")
        if not any("invoice" in e.lower() for e in case.evidence):
            verdict = "flag"
            notes.append("no invoice evidence attached")
        known = [r for r in recalled if r.kind == "knowledge"]
        if known:
            notes.append(f"reused {len(known)} shared knowledge record(s)")
        if verdict == "pass":
            notes.append("evidence coverage sufficient")
        return Review(self.name, verdict, notes)


class Coordinator:
    name = "coordinator"

    def __init__(self, store: MemoryStore, logic=None, info=None):
        self.store = store
        self.logic = logic or LogicReviewer()
        self.info = info or InfoReviewer()

    def run_case(self, case: Case) -> dict:
        """Full audit loop; every step lands in shared memory as a trace."""
        # Two recalls merged: case history, plus corrections/rules for this
        # vendor, which semantic ranking can otherwise crowd out with
        # near-duplicate case records. Corrections first so reviewers see
        # the governing fact before the history it supersedes.
        history = self.store.search(f"{case.vendor} {case.invoice_no} {case.claim}", limit=10)
        corrections = [r for r in self.store.search(
            f"{case.vendor} suspended correction reject rule", limit=10)
            if r.kind == "correction"]
        seen, recalled = set(), []
        for r in corrections + history:
            if r.id not in seen:
                seen.add(r.id)
                recalled.append(r)
        self.store.add(MemoryRecord(
            kind="evidence", agent=self.name, case_id=case.case_id,
            title=f"Case opened: {case.claim}",
            body=f"vendor={case.vendor} invoice={case.invoice_no} amount={case.amount} "
                 f"evidence={case.evidence} recalled={len(recalled)} prior records",
            tags=[case.vendor.lower(), "case"],
        ))
        reviews = [self.logic.review(case, recalled), self.info.review(case, recalled)]
        for rev in reviews:
            self.store.add(MemoryRecord(
                kind="review", agent=rev.agent, case_id=case.case_id,
                title=f"{rev.agent}: {rev.verdict}",
                body="; ".join(rev.notes), tags=[case.vendor.lower(), "review"],
            ))
        decision = "approved" if all(r.verdict == "pass" for r in reviews) else "rejected"
        rec = self.store.add(MemoryRecord(
            kind="decision", agent=self.name, case_id=case.case_id,
            title=f"Decision: {decision}",
            body=f"{case.claim} vendor={case.vendor} invoice={case.invoice_no} "
                 f"amount={case.amount} -> {decision} because "
                 + "; ".join(n for r in reviews for n in r.notes),
            tags=[case.vendor.lower(), "decision"],
        ))
        return {"case_id": case.case_id, "decision": decision,
                "decision_record": rec.id, "recalled": len(recalled),
                "reviews": [(r.agent, r.verdict, r.notes) for r in reviews]}

    def correct(self, record_id: str, title: str, body: str, agent: str = "coordinator") -> MemoryRecord:
        """A correction supersedes the old record; future recall uses the new fact."""
        return self.store.add(MemoryRecord(
            kind="correction", agent=agent, title=title, body=body,
            supersedes=record_id, tags=["correction"],
        ))

    def explain(self, case_id: str) -> str:
        """The 2-minute audit answer: why did the agents act this way?"""
        lines = [f"Audit trace for case {case_id}:"]
        for r in self.store.trace(case_id):
            lines.append(f"- [{r.kind}] {r.agent}: {r.title} -- {r.body}")
        return "\n".join(lines)
