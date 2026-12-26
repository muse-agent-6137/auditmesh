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
import urllib.error
import urllib.request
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
    """Real Meko datapack over MCP (streamable HTTP, JSON-RPC 2.0).

    Works against a local open-source Meko server (no account; the local
    token, if the server requires one, goes in MEKO_API_KEY) or Meko Cloud
    (account API key in MEKO_API_KEY). Configuration is environment-only:

      MEKO_MCP_URL     MCP endpoint, e.g. http://127.0.0.1:7777/mcp (local)
                       or the hosted cloud MCP endpoint
      MEKO_API_KEY     bearer token/key, runtime only, never in code
      MEKO_DATAPACK_ID datapack shared by all agents (optional locally,
                       where a default datapack exists)
      MEKO_CONVERSATION_ID conversation id from conversation_create;
                       Meko Cloud requires it on memory add/search
      MEKO_TOOL_ADD / MEKO_TOOL_SEARCH
                       override tool names; by default tools are discovered
                       via tools/list and matched by name pattern

    Each MemoryRecord is written as one datapack memory whose content embeds
    the full typed record as JSON behind a marker, so search results can be
    reconstructed exactly (kind/agent/case/supersedes survive the round trip)
    while remaining human-readable in the datapack. Argument names are
    adapted to each tool's advertised inputSchema, so local and cloud tool
    variants both work. Superseded records are filtered client-side on
    recall, matching LocalMemoryStore semantics.
    """

    _MARKER = "AUDITMESH_RECORD "
    _ADD_PATTERNS = ("add_memory", "memory_add", "memory_create", "add_context", "save_memory")
    _SEARCH_PATTERNS = ("memory_search", "search_memory", "context_search", "search_context", "memory_query")
    _GET_ALL_PATTERNS = ("memory_get_all", "get_all_memories", "memory_list")

    def __init__(self, url: str = "", api_key: str = "", datapack_id: str = "",
                 conversation_id: str = "", timeout: float = 30.0) -> None:
        self.url = url or os.environ.get("MEKO_MCP_URL", "")
        self.api_key = api_key or os.environ.get("MEKO_API_KEY", "")
        self.datapack_id = datapack_id or os.environ.get("MEKO_DATAPACK_ID", "")
        self.conversation_id = conversation_id or os.environ.get("MEKO_CONVERSATION_ID", "")
        self.timeout = timeout
        self._session_id = ""
        self._rpc_id = 0
        self._tools: dict[str, dict[str, Any]] | None = None
        self._initialized = False

    # -- transport ------------------------------------------------------
    def _require_config(self) -> None:
        if not self.url:
            raise RuntimeError(
                "Meko not configured: set MEKO_MCP_URL to the local MCP "
                "endpoint (open-source server, no account) or the cloud MCP "
                "endpoint, plus MEKO_API_KEY / MEKO_DATAPACK_ID as needed."
            )

    def _rpc(self, method: str, params: dict[str, Any] | None = None,
             notification: bool = False) -> Any:
        self._require_config()
        self._rpc_id += 1
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if not notification:
            payload["id"] = self._rpc_id
        if params is not None:
            payload["params"] = params
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": "auditmesh/0.2",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        req = urllib.request.Request(
            self.url, data=json.dumps(payload).encode("utf-8"),
            headers=headers, method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
                if sid:
                    self._session_id = sid
                raw = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:300]
            raise RuntimeError(f"Meko MCP {method} HTTP {e.code}: {body}") from e
        except OSError as e:
            raise RuntimeError(f"Meko MCP {method} unreachable at {self.url}: {e}") from e
        if notification or not raw.strip():
            return None
        messages = []
        if "text/event-stream" in raw or raw.lstrip().startswith("event:"):
            for line in raw.splitlines():
                if line.startswith("data:"):
                    chunk = line[5:].strip()
                    if chunk and chunk != "[DONE]":
                        messages.append(json.loads(chunk))
        else:
            messages.append(json.loads(raw))
        for msg in messages:
            if isinstance(msg, dict) and msg.get("id") == self._rpc_id:
                if "error" in msg:
                    raise RuntimeError(f"Meko MCP {method} error: {msg['error']}")
                return msg.get("result")
        # Some servers omit id echo on single responses; take the last result.
        for msg in reversed(messages):
            if isinstance(msg, dict) and "result" in msg:
                return msg["result"]
        raise RuntimeError(f"Meko MCP {method}: no result in response")

    def _ensure_ready(self) -> None:
        if self._initialized:
            return
        self._rpc("initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "auditmesh", "version": "0.2"},
        })
        try:
            self._rpc("notifications/initialized", {}, notification=True)
        except RuntimeError:
            pass  # stateless servers may reject the notification; harmless
        self._initialized = True

    def _discover_tools(self) -> dict[str, dict[str, Any]]:
        if self._tools is None:
            self._ensure_ready()
            result = self._rpc("tools/list", {}) or {}
            self._tools = {t.get("name", ""): t for t in result.get("tools", [])}
        return self._tools

    def _pick_tool(self, env_name: str, patterns: tuple[str, ...]) -> tuple[str, dict[str, Any]]:
        tools = self._discover_tools()
        override = os.environ.get(env_name, "")
        if override:
            if override not in tools:
                raise RuntimeError(f"{env_name}={override} not offered by server; "
                                   f"available: {sorted(tools)}")
            return override, tools[override]
        for pat in patterns:
            for name, tool in tools.items():
                if pat in name.lower():
                    return name, tool
        raise RuntimeError(f"no Meko tool matching {patterns}; available: {sorted(tools)}")

    def _arguments(self, tool: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
        """Fill only argument names the tool schema advertises (synonym-aware)."""
        schema = tool.get("inputSchema") or tool.get("input_schema") or {}
        props = schema.get("properties") or {}
        if not props:
            return {k: v for k, v in values.items() if v not in ("", None)}
        synonyms = {
            "content": ("content", "text", "memory", "value", "body", "input", "message"),
            "query": ("query", "search_query", "text", "input", "q", "question"),
            "datapack_id": ("datapack_id", "datapack", "datapack_name", "workspace_id"),
            "limit": ("limit", "top_k", "max_results", "count", "n"),
            "title": ("title", "name", "summary"),
            "tags": ("tags", "labels"),
            "metadata": ("metadata", "meta", "attributes"),
            "conversation_id": ("conversation_id",),
            "agent_id": ("agent_id",),
        }
        args: dict[str, Any] = {}
        for key, value in values.items():
            if value in ("", None, []):
                continue
            for candidate in synonyms.get(key, (key,)):
                if candidate in props and candidate not in args:
                    # Meko Cloud types metadata as a JSON string.
                    if candidate == "metadata" and isinstance(value, dict):
                        value = json.dumps(value, ensure_ascii=False)
                    args[candidate] = value
                    break
        return args

    def _call_tool(self, env_name: str, patterns: tuple[str, ...],
                   values: dict[str, Any]) -> Any:
        name, tool = self._pick_tool(env_name, patterns)
        result = self._rpc("tools/call", {
            "name": name, "arguments": self._arguments(tool, values),
        })
        if isinstance(result, dict) and result.get("isError"):
            raise RuntimeError(f"Meko tool {name} error: {self._result_text(result)[:300]}")
        return result

    @staticmethod
    def _result_text(result: Any) -> str:
        parts: list[str] = []
        if isinstance(result, dict):
            for item in result.get("content", []) or []:
                if isinstance(item, dict) and item.get("type") == "text":
                    parts.append(str(item.get("text", "")))
            structured = result.get("structuredContent")
            if structured is not None:
                parts.append(json.dumps(structured, ensure_ascii=False))
            if not parts:
                parts.append(json.dumps(result, ensure_ascii=False))
        elif result is not None:
            parts.append(str(result))
        return "\n".join(parts)

    def _parse_records(self, text: str) -> list[MemoryRecord]:
        # Meko Cloud wraps memories in a JSON envelope, so the embedded
        # record JSON arrives escaped; unwrap every string in the envelope
        # (results[].memory, memories[].data, ...) and parse markers there.
        candidates = [text]
        try:
            envelope = json.loads(text)
        except ValueError:
            envelope = None
        stack = [envelope]
        while stack:
            node = stack.pop()
            if isinstance(node, str):
                candidates.append(node)
            elif isinstance(node, dict):
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
        records: list[MemoryRecord] = []
        decoder = json.JSONDecoder()
        for candidate in candidates:
            start = 0
            while True:
                idx = candidate.find(self._MARKER, start)
                if idx < 0:
                    break
                brace = candidate.find("{", idx)
                if brace < 0:
                    break
                try:
                    data, end = decoder.raw_decode(candidate[brace:])
                except ValueError:
                    break
                start = brace + end
                if isinstance(data, dict) and "kind" in data:
                    try:
                        records.append(MemoryRecord(**{
                            k: data[k] for k in
                            ("kind", "agent", "title", "body", "case_id", "tags",
                             "supersedes", "id", "ts") if k in data
                        }))
                    except TypeError:
                        continue
        return records

    # -- MemoryStore interface -------------------------------------------
    def add(self, record: MemoryRecord) -> MemoryRecord:
        record.title = redact(record.title)
        record.body = redact(record.body)
        content = (
            f"[{record.kind}] {record.title} -- {record.body} "
            f"(agent={record.agent} case={record.case_id} tags={','.join(record.tags)})\n"
            + self._MARKER + json.dumps(record.to_dict(), ensure_ascii=False)
        )
        self._call_tool("MEKO_TOOL_ADD", self._ADD_PATTERNS, {
            "content": content,
            "title": record.title,
            "tags": record.tags,
            "datapack_id": self.datapack_id,
            "conversation_id": self.conversation_id,
            "metadata": {"kind": record.kind, "agent": record.agent,
                         "case_id": record.case_id, "record_id": record.id,
                         "supersedes": record.supersedes},
        })
        return record

    def _all_records(self, max_pages: int = 5) -> list[MemoryRecord]:
        """Exact listing via memory_get_all, when the server offers it.

        Semantic search is eventually consistent and ranking can crowd out
        the one record that matters (a duplicate invoice, a correction).
        Audit recall therefore merges semantic hits with an exact scan of
        the datapack listing, keyword-scored client-side. Servers without
        a listing tool simply return [] here and search stays semantic-only.
        """
        records: list[MemoryRecord] = []
        try:
            for page in range(1, max_pages + 1):
                result = self._call_tool("MEKO_TOOL_GET_ALL", self._GET_ALL_PATTERNS, {
                    "datapack_id": self.datapack_id,
                    "conversation_id": self.conversation_id,
                    "page": page,
                    "page_size": 100,
                })
                batch = self._parse_records(self._result_text(result))
                records.extend(batch)
                if len(batch) < 100:
                    break
        except RuntimeError:
            return records
        return records

    def search(self, query: str, kind: str = "", limit: int = 5) -> list[MemoryRecord]:
        # Over-fetch so client-side kind/supersede filtering still fills limit.
        result = self._call_tool("MEKO_TOOL_SEARCH", self._SEARCH_PATTERNS, {
            "query": query,
            "datapack_id": self.datapack_id,
            "conversation_id": self.conversation_id,
            "limit": max(limit * 4, 20),
        })
        records = self._parse_records(self._result_text(result))
        terms = [t for t in re.split(r"\W+", query.lower()) if len(t) > 2]
        exact = []
        for r in self._all_records():
            hay = f"{r.title} {r.body} {' '.join(r.tags)}".lower()
            score = sum(hay.count(t) for t in terms)
            if score:
                exact.append((score, r.ts, r))
        exact.sort(key=lambda x: (x[0], x[1]), reverse=True)
        # Exact keyword matches first: they carry invoice/vendor identity
        # that semantic ranking may miss; semantic hits fill the rest.
        records = [r for _, _, r in exact] + records
        superseded = {r.supersedes for r in records if r.supersedes}
        out, seen = [], set()
        for r in records:
            if r.id in seen or r.id in superseded:
                continue
            if kind and r.kind != kind:
                continue
            seen.add(r.id)
            out.append(r)
            if len(out) >= limit:
                break
        return out

    def trace(self, case_id: str) -> list[MemoryRecord]:
        exact = [r for r in self._all_records() if r.case_id == case_id]
        if exact:
            exact.sort(key=lambda r: r.ts)
            return exact
        result = self._call_tool("MEKO_TOOL_SEARCH", self._SEARCH_PATTERNS, {
            "query": f"case={case_id}",
            "datapack_id": self.datapack_id,
            "conversation_id": self.conversation_id,
            "limit": 100,
        })
        records = [r for r in self._parse_records(self._result_text(result))
                   if r.case_id == case_id]
        records.sort(key=lambda r: r.ts)
        return records

    def health(self) -> dict[str, Any]:
        """Verify endpoint + tool discovery without writing anything."""
        tools = self._discover_tools()
        return {"url": self.url, "datapack_id": self.datapack_id or "(default)",
                "tools": sorted(tools)}


def default_store(path: str = "auditmesh_memory.json") -> MemoryStore:
    if os.environ.get("AUDITMESH_BACKEND") == "meko":
        return MekoMemoryStore()
    return LocalMemoryStore(path)
