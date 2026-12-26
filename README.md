# AuditMesh — agents that show their work

**ContextCon (YugabyteDB / HackerEarth) submission draft**
Theme: **07 Best auditability — "Show Your Work"** (also targets the
Best Use of Shared Memory award).

Three AI agents audit expense/vendor claims together. They do not share a
chat log; they share one governed memory — a **Meko datapack** — so every
decision, piece of evidence, review and correction is written once and
recalled by whichever agent needs it next, in any later session.

- **Coordinator** opens the case, recalls prior context, decides, and can
  explain any past decision from the trace in under two minutes.
- **Logic reviewer** (DeepSeek-backed in production) checks arithmetic,
  duplicate invoices and rule conflicts against shared memory.
- **Info reviewer** (Doubao-backed in production) checks evidence coverage
  and reuses shared knowledge records.

The learning loop is the point: when a vendor is suspended, one correction
record supersedes the old decision. Superseded facts stop being recalled as
truth, and the next claim from that vendor is rejected automatically — no
agent is re-prompted, no context is re-stuffed.

## Run it (offline, no keys)

```sh
python3 examples/demo.py
python3 -m unittest discover -s tests -v
```

The demo approves a claim, then rejects the same invoice resubmitted in a
new case, because the decision lives in shared memory, not in a session.

## Architecture

```
Case ──> Coordinator ──recall──> ┌──────────────────────────────┐
              │                  │  Shared memory (datapack)     │
              ├─ Logic reviewer ─┤  evidence · reviews ·         │
              ├─ Info reviewer ──┤  decisions · corrections ·    │
              └─ Decision ──────>│  knowledge, full trace/case   │
                                 └──────────────────────────────┘
```

`MemoryStore` is the only seam. `LocalMemoryStore` is a dependency-free
JSON simulation of a datapack so the project runs anywhere;
`MekoMemoryStore` is the same interface pointed at a real Meko datapack
over MCP (hosted cloud or local open-source server), configured purely
through environment variables — see `.env.example`. Secrets are redacted
before anything reaches shared memory.

## How this maps to judging

| Criterion | Weight | Where it shows |
|---|---|---|
| Use of Meko | 30% | One datapack holds conversations/evidence, memory, knowledge, artifacts and decision traces; all three agents read and write it; corrections supersede instead of duplicating |
| Impact & usefulness | 25% | Duplicate-payment and audit-trail pain is real in finance ops; explainability is a compliance requirement, not a feature |
| Technical execution | 20% | Working loop, typed records, offline tests, clean backend seam |
| Innovation | 15% | Correction-supersede semantics: memory that can change its mind, with provenance |
| Presentation | 10% | 5-minute demo: approve → duplicate caught → correction flips future decisions → trace explains why |

## Status

Scaffold with a tested closed loop on the local memory simulation.
Remaining: register the datapack, wire the MCP transport in
`MekoMemoryStore`, swap the deterministic reviewers for live LLM adapters,
record the demo video. All data in this repo is synthetic.
