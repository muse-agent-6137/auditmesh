"""Shared-memory layer.

LocalMemoryStore is a dependency-free stand-in for a Meko datapack so the
project runs and tests offline. MekoMemoryStore reserves the real interface:
one datapack shared by every agent, reached over MCP (cloud or local server),
with the API key supplied through the environment at runtime -- never in code.
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol


@dataclass
class MemoryRecord:
    kind: str  # decision | evidence | review | correction | knowledge
    agent: str
    title: str
    body: str
    case_id: str = ""
    tags: list[str] = field(default_factory=list)
    supersedes: str = ""  # record id this correction replaces
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    ts: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_SECRET = re.compile(r"(sk-[A-Za-z0-9]{8,}|mko_tkn_[A-Za-z0-9]+|api[_-]?key\s*[:=]\s*\S+)", re.I)


def redact(text: str) -> str:
    """Never let a credential reach shared memory."""
    return _SECRET.sub("[REDACTED]", text)


class MemoryStore(Protocol):
    def add(self, record: MemoryRecord) -> MemoryRecord: ...
    def search(self, query: str, kind: str = "", limit: int = 5) -> list[MemoryRecord]: ...
    def trace(self, case_id: str) -> list[MemoryRecord]: ...


class LocalMemoryStore:
    """JSON-file datapack simulation: append-only, keyword search, full trace."""

    def __init__(self, path: str | Path = "auditmesh_memory.json"):
        self.path = Path(path)
        self._records: list[MemoryRecord] = []
        if self.path.exists():
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self._records = [MemoryRecord(**r) for r in raw]

    def _save(self) -> None:
        self.path.write_text(
            json.dumps([r.to_dict() for r in self._records], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def add(self, record: MemoryRecord) -> MemoryRecord:
        record.title = redact(record.title)
        record.body = redact(record.body)
        self._records.append(record)
        self._save()
        return record

    def search(self, query: str, kind: str = "", limit: int = 5) -> list[MemoryRecord]:
        terms = [t for t in re.split(r"\W+", query.lower()) if len(t) > 2]
        superseded = {r.supersedes for r in self._records if r.supersedes}
        scored = []
        for r in self._records:
            if kind and r.kind != kind:
                continue
            if r.id in superseded:  # corrected facts stop being recalled as truth
                continue
            hay = f"{r.title} {r.body} {' '.join(r.tags)}".lower()
            score = sum(hay.count(t) for t in terms)
            if score:
                scored.append((score, r.ts, r))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [r for _, _, r in scored[:limit]]

    def trace(self, case_id: str) -> list[MemoryRecord]:
        return [r for r in self._records if r.case_id == case_id]

    def all(self) -> list[MemoryRecord]:
        return list(self._records)


class MekoMemoryStore:
    """Real Meko datapack over MCP. Interface reserved; wired at registration.

    Configuration comes from the environment only:
      MEKO_MCP_URL     hosted or local MCP endpoint
      MEKO_API_KEY     datapack API key (secret, runtime only)
      MEKO_DATAPACK_ID datapack shared by all agents
    Each MemoryRecord maps to one datapack memory/knowledge entry; `search`
    maps to Meko context search; `trace` maps to the decision trace of a case.
    """

    def __init__(self) -> None:
        self.url = os.environ.get("MEKO_MCP_URL", "")
        self.api_key = os.environ.get("MEKO_API_KEY", "")
        self.datapack_id = os.environ.get("MEKO_DATAPACK_ID", "")

    def _require_config(self) -> None:
        if not (self.url and self.api_key and self.datapack_id):
            raise RuntimeError(
                "Meko not configured: set MEKO_MCP_URL, MEKO_API_KEY, "
                "MEKO_DATAPACK_ID after registering a datapack."
            )

    def add(self, record: MemoryRecord) -> MemoryRecord:
        self._require_config()
        raise NotImplementedError("MCP transport wired once the datapack exists")

    def search(self, query: str, kind: str = "", limit: int = 5) -> list[MemoryRecord]:
        self._require_config()
        raise NotImplementedError("MCP transport wired once the datapack exists")

    def trace(self, case_id: str) -> list[MemoryRecord]:
        self._require_config()
        raise NotImplementedError("MCP transport wired once the datapack exists")


def default_store(path: str = "auditmesh_memory.json") -> MemoryStore:
    if os.environ.get("AUDITMESH_BACKEND") == "meko":
        return MekoMemoryStore()
    return LocalMemoryStore(path)
