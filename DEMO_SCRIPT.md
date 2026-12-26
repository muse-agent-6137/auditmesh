# AuditMesh demo video — script & recording plan (< 5 min, no face)

Format: screen recording of the terminal + slides, AI voiceover (English),
burned-in captions. No person on camera. A captioned silent cut is already
generated at `evidence/auditmesh_demo.mp4` (~2:55); re-record with the
voiceover track below for the final submission, or layer TTS audio over the
same cut — scene timings already match the narration.

## Scenes (total ≈ 2:30, well under the 5-minute cap)

| # | Time | Screen | Voiceover |
|---|---|---|---|
| 1 | 0:00–0:20 | Title slide: AuditMesh — agents that show their work | "Three AI agents audit expense claims together. They don't share a chat log. They share one governed memory: a Meko datapack." |
| 2 | 0:20–0:50 | Architecture diagram; highlight datapack | "The coordinator opens each case and recalls prior context. A DeepSeek-backed logic reviewer checks arithmetic and duplicates. A Doubao-backed info reviewer checks evidence. Every step is written back to the same datapack." |
| 3 | 0:50–1:20 | Terminal: `python3 examples/demo.py --llm`, case c1 approved | "First claim: cloud hosting, invoice INV-100. Both reviewers pass, with live model notes. The decision and its reasons land in shared memory." |
| 4 | 1:20–1:50 | Same terminal, case c2 rejected | "Same invoice, new case, new session. The agents recall the earlier decision from the datapack and reject the duplicate automatically. Nobody re-prompted them." |
| 5 | 1:50–2:15 | Correction scene: vendor suspended, next claim flips | "When a vendor is suspended, one correction record supersedes the old decision. Superseded facts stop being recalled as truth, and future claims flip to rejected — memory that can change its mind, with provenance." |
| 6 | 2:15–2:30 | Audit trace printout + closing slide | "And any decision can be explained from its trace in under two minutes. AuditMesh: agents that show their work." |

## Recording checklist (final cut)

1. Terminal at large font, run `python3 examples/demo.py --llm` fresh;
   keep the real DeepSeek/Doubao notes visible (they are the proof).
2. If a real Meko datapack is configured, run `--meko --llm` instead and
   show `Meko health:` tool discovery in scene 2.
3. Voiceover: any free TTS (no face, no real voice needed); captions from
   the table above.
4. Export 1280×720 MP4, verify duration < 5:00 and audio present before
   uploading to the submission form.
