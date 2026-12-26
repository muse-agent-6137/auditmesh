import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from auditmesh import Case, Coordinator, LocalMemoryStore, MemoryRecord  # noqa: E402
from auditmesh.memory import redact  # noqa: E402


class AuditMeshTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = LocalMemoryStore(Path(self.tmp.name) / "mem.json")
        self.coord = Coordinator(self.store)

    def tearDown(self):
        self.tmp.cleanup()

    def good_case(self, cid="c1", invoice="INV-100"):
        return Case(cid, "Reimburse cloud hosting", 120.0, "AcmeCloud", invoice,
                    ["invoice pdf", "bank statement"])

    def test_closed_loop_approves_and_traces(self):
        out = self.coord.run_case(self.good_case())
        self.assertEqual(out["decision"], "approved")
        kinds = [r.kind for r in self.store.trace("c1")]
        self.assertEqual(kinds, ["evidence", "review", "review", "decision"])
        self.assertIn("approved", self.coord.explain("c1"))

    def test_duplicate_invoice_rejected_from_shared_memory(self):
        self.coord.run_case(self.good_case("c1"))
        out = self.coord.run_case(self.good_case("c2"))  # same invoice, new case
        self.assertEqual(out["decision"], "rejected")
        self.assertGreaterEqual(out["recalled"], 1)

    def test_missing_evidence_flagged(self):
        case = Case("c3", "Reimburse travel", 50.0, "RailCo", "INV-200", ["receipt"])
        self.assertEqual(self.coord.run_case(case)["decision"], "rejected")

    def test_correction_supersedes_and_changes_future_decisions(self):
        out = self.coord.run_case(self.good_case("c1"))
        self.coord.correct(out["decision_record"], "AcmeCloud suspended",
                           "AcmeCloud invoices must be rejected until re-verified")
        hits = self.store.search("AcmeCloud decision", kind="decision")
        self.assertEqual(hits, [])  # superseded decision no longer recalled
        out2 = self.coord.run_case(self.good_case("c2", invoice="INV-101"))
        self.assertEqual(out2["decision"], "rejected")

    def test_secrets_redacted_before_memory(self):
        self.store.add(MemoryRecord("knowledge", "coordinator", "key note",
                                    "token sk-1234567890abcdef and mko_tkn_xyz"))
        body = self.store.all()[-1].body
        self.assertNotIn("sk-1234567890abcdef", body)
        self.assertNotIn("mko_tkn_xyz", body)
        self.assertEqual(redact("api_key=abc123"), "[REDACTED]")

    def test_persistence_across_sessions(self):
        self.coord.run_case(self.good_case("c1"))
        reopened = LocalMemoryStore(self.store.path)
        self.assertEqual(len(reopened.trace("c1")), 4)


if __name__ == "__main__":
    unittest.main()
