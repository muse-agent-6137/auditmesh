"""Live LLM reviewer adapters with deterministic fallback.

LogicReviewer is backed by DeepSeek and InfoReviewer by Doubao through the
existing Muse custom-connector helper scripts (credentials stay inside the
connector; this code never sees a key):

  ~/workspace/custom-connectors/custom.deepseek/bin/deepseek_chat.py
  ~/workspace/custom-connectors/custom.doubao/bin/doubao_chat.py

Script paths and timeout are overridable via environment:
  AUDITMESH_DEEPSEEK_SCRIPT, AUDITMESH_DOUBAO_SCRIPT, AUDITMESH_LLM_TIMEOUT

Safety merge rule: the deterministic check is the floor. An LLM may add a
flag or extra notes, but it can never turn a deterministic flag into a pass.
Any failure (missing script, timeout, non-zero exit, unparseable reply)
falls back to the deterministic review with a note saying so.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from .agents import Case, InfoReviewer, LogicReviewer, Review
from .memory import MemoryRecord

_DEFAULT_SCRIPTS = {
    "deepseek": "~/workspace/custom-connectors/custom.deepseek/bin/deepseek_chat.py",
    "doubao": "~/workspace/custom-connectors/custom.doubao/bin/doubao_chat.py",
}
_ENV_SCRIPTS = {"deepseek": "AUDITMESH_DEEPSEEK_SCRIPT",
                "doubao": "AUDITMESH_DOUBAO_SCRIPT"}


def _script_for(provider: str) -> Path:
    raw = os.environ.get(_ENV_SCRIPTS[provider], _DEFAULT_SCRIPTS[provider])
    return Path(raw).expanduser()


def _timeout() -> float:
    try:
        return float(os.environ.get("AUDITMESH_LLM_TIMEOUT", "90"))
    except ValueError:
        return 90.0


def call_llm(provider: str, prompt: str) -> str:
    """Run the connector helper; raise on any failure (caller falls back)."""
    script = _script_for(provider)
    if not script.exists():
        raise FileNotFoundError(f"{provider} helper not found: {script}")
    proc = subprocess.run(
        [sys.executable, str(script), prompt],
        capture_output=True, text=True, timeout=_timeout(),
    )
    if proc.returncode != 0:
        raise RuntimeError(f"{provider} helper exit {proc.returncode}: "
                           f"{proc.stderr.strip()[:200]}")
    reply = proc.stdout.strip()
    if not reply:
        raise RuntimeError(f"{provider} helper returned empty reply")
    return reply


def _parse_verdict(reply: str) -> tuple[str, list[str]]:
    """Extract {"verdict": ..., "notes": [...]} tolerantly from a reply."""
    match = re.search(r"\{.*\}", reply, re.S)
    if not match:
        raise ValueError("no JSON object in LLM reply")
    data = json.loads(match.group(0))
    verdict = str(data.get("verdict", "")).lower()
    if verdict not in ("pass", "flag"):
        raise ValueError(f"bad verdict: {verdict!r}")
    notes = data.get("notes") or []
    if isinstance(notes, str):
        notes = [notes]
    return verdict, [str(n)[:300] for n in notes][:5]


class LLMReviewer:
    """Wraps a deterministic reviewer with a live LLM second opinion."""

    provider = ""
    role = ""

    def __init__(self, fallback):
        self.fallback = fallback
        self.name = fallback.name

    def _prompt(self, case: Case, recalled: list[MemoryRecord],
                base: Review) -> str:
        memory_lines = "\n".join(
            f"- [{r.kind}] {r.title}: {r.body}" for r in recalled[:8]
        ) or "- (no prior records recalled)"
        return (
            f"You are the {self.role} in a three-agent expense audit. "
            "All data is synthetic. Review the case against the shared "
            "memory recalled from the datapack.\n"
            f"Case: claim={case.claim!r} amount={case.amount} "
            f"vendor={case.vendor!r} invoice={case.invoice_no!r} "
            f"evidence={case.evidence}\n"
            f"Recalled shared memory:\n{memory_lines}\n"
            f"Deterministic check already said: {base.verdict} "
            f"({'; '.join(base.notes)}).\n"
            "Reply with ONLY a JSON object, no markdown: "
            '{"verdict": "pass" or "flag", "notes": ["short reason", ...]}. '
            "Flag duplicates, suspended vendors, missing evidence, or "
            "amount/rule inconsistencies."
        )

    def review(self, case: Case, recalled: list[MemoryRecord]) -> Review:
        base = self.fallback.review(case, recalled)
        try:
            reply = call_llm(self.provider, self._prompt(case, recalled, base))
            verdict, notes = _parse_verdict(reply)
        except Exception as exc:  # deterministic fallback, never crash the loop
            return Review(self.name, base.verdict,
                          base.notes + [f"{self.provider} unavailable "
                                        f"({type(exc).__name__}), deterministic fallback"])
        merged_notes = base.notes + [f"{self.provider}: {n}" for n in notes]
        # LLM can raise a flag, never clear a deterministic one.
        merged_verdict = "flag" if "flag" in (base.verdict, verdict) else "pass"
        return Review(self.name, merged_verdict, merged_notes)


class DeepSeekLogicReviewer(LLMReviewer):
    provider = "deepseek"
    role = "logic reviewer (arithmetic, duplicates, rule conflicts)"

    def __init__(self):
        super().__init__(LogicReviewer())


class DoubaoInfoReviewer(LLMReviewer):
    provider = "doubao"
    role = "information reviewer (evidence coverage and freshness)"

    def __init__(self):
        super().__init__(InfoReviewer())
