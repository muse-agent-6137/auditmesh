# AuditMesh — agents that show their work

**ContextCon (YugabyteDB / HackerEarth) submission**
Theme: **07 Best auditability — "Show Your Work"** (also targets the
Best Use of Shared Memory award).

Three AI agents audit expense/vendor claims together. They do not share a
chat log; they share one governed memory — a **Meko datapack** — so every
decision, piece of evidence, review and correction is written once and
recalled by whichever agent needs it next, in any later session.

- **Coordinator** opens the case, recalls prior context, decides, and can
  explain any past decision from the trace in under two minutes.
- **Logic reviewer** (DeepSeek-backed) checks arithmetic, duplicate
  invoices and rule conflicts against shared memory.
- **Info reviewer** (Doubao-backed) checks evidence coverage and reuses
  shared knowledge records.

The learning loop is the point: when a vendor is suspended, one correction
record supersedes the old decision. Superseded facts stop being recalled as
truth, and the next claim from that vendor is rejected automatically — no
agent is re-prompted, no context is re-stuffed.

## Run it

```sh
python3 examples/demo.py            # offline: deterministic, local memory
python3 examples/demo.py --llm      # live DeepSeek + Doubao reviewers
python3 examples/demo.py --meko     # real Meko datapack over MCP (env below)
python3 -m unittest discover -s tests -v   # 14 tests
```

The demo approves a claim, then rejects the same invoice resubmitted in a
new case, because the decision lives in shared memory, not in a session.
Captured runs are in `evidence/` (`demo_offline.txt`, `demo_llm_live.txt`, `demo_meko_live.txt` (real Meko Cloud
 datapack + live reviewers, 2026-12-27),
and a captioned demo video `auditmesh_demo.mp4`; script in `DEMO_SCRIPT.md`).

### Live reviewers (`--llm`)

`auditmesh.llm` wraps each deterministic reviewer with a live model —
DeepSeek for logic, Doubao for information — via connector helper scripts
(paths/timeout overridable: `AUDITMESH_DEEPSEEK_SCRIPT`,
`AUDITMESH_DOUBAO_SCRIPT`, `AUDITMESH_LLM_TIMEOUT`). The deterministic check
is the floor: a model may add a flag, never clear one. Any helper failure
falls back to the deterministic review with a note saying so, so the loop
never crashes on a model outage.

### Real Meko datapack (`--meko`)

`MekoMemoryStore` is a streamable-HTTP MCP client (JSON-RPC 2.0,
initialize + session header + SSE/JSON responses). It discovers tools via
`tools/list`, matches memory add/search tools by name (overridable with
`MEKO_TOOL_ADD` / `MEKO_TOOL_SEARCH`), and adapts argument names to each
tool's advertised `inputSchema`, so local and cloud tool variants both
work. Configuration is environment-only (see `.env.example`):

- **Local open-source Meko (no account):** run the local server, then
  `MEKO_MCP_URL=http://127.0.0.1:7777/mcp` (plus `MEKO_API_KEY` set to the
  local token if your server requires one; `MEKO_DATAPACK_ID` optional —
  the default datapack is used).
- **Meko Cloud:** sign up, create a datapack and an API key, then set
  `MEKO_MCP_URL` to the cloud MCP endpoint, `MEKO_API_KEY` to the key and
  `MEKO_DATAPACK_ID` to the datapack and `MEKO_CONVERSATION_ID` to an id
  from `conversation_create` (Meko Cloud requires it on memory add/search).
  Keys are runtime-only, never in code.

Each typed record (evidence / review / decision / correction / knowledge)
is written as one datapack memory with the full record embedded as JSON, so
kind, agent, case and supersedes links survive the round trip exactly while
staying human-readable in the datapack. Secrets are redacted before
anything reaches shared memory. The transport is covered by tests against a
mock MCP server (`tests/test_meko_and_llm.py`); `MekoMemoryStore.health()`
verifies endpoint + tool discovery without writing.

## Architecture

```
Case ──> Coordinator ──recall──> ┌──────────────────────────────┐
              │                  │  Shared memory (datapack)     │
              ├─ Logic reviewer ─┤  evidence · reviews ·         │
              ├─ Info reviewer ──┤  decisions · corrections ·    │
              └─ Decision ──────>│  knowledge, full trace/case   │
                                 └──────────────────────────────┘
```

`MemoryStore` is the only seam: `LocalMemoryStore` (dependency-free JSON,
runs anywhere) and `MekoMemoryStore` (real datapack over MCP) implement the
same interface, including correction-supersede recall semantics.

## How this maps to judging

| Criterion | Weight | Where it shows |
|---|---|---|
| Use of Meko | 30% | One datapack holds evidence, reviews, decisions, corrections and knowledge; all three agents read and write it over MCP; corrections supersede instead of duplicating; trace = decision trace |
| Impact & usefulness | 25% | Duplicate-payment and audit-trail pain is real in finance ops; explainability is a compliance requirement, not a feature |
| Technical execution | 20% | Working loop, typed records, 14 offline tests incl. mock-MCP transport, deterministic floor under live LLMs, clean backend seam |
| Innovation | 15% | Correction-supersede semantics: memory that can change its mind, with provenance |
| Presentation | 10% | Demo: approve → duplicate caught by shared memory → correction flips future decisions → trace explains why (`DEMO_SCRIPT.md`, `evidence/auditmesh_demo.mp4`) |

## Status

Closed loop verified four ways: offline deterministic, live
DeepSeek + Doubao reviewers (`evidence/demo_llm_live.txt`), MCP transport
against a mock Meko server in tests, and a real Meko Cloud datapack named
`auditmesh` with live reviewers on 2026-12-27
(`evidence/demo_meko_live.txt`): first claim approved, duplicate invoice
rejected from shared memory, vendor-suspension correction superseded the
approval and the next claim was rejected, with full traces recalled from
the datapack. One honest caveat found live: Meko semantic search is
eventually consistent, so recall merges semantic hits with an exact
`memory_get_all` scan, keyword-scored client-side. Remaining for final
submission: record the final voiceover cut, upload, and submit.
All data in this repo is synthetic.
