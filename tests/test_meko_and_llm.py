"""Meko MCP transport (mock server) and LLM adapter (fake helper) tests."""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from auditmesh import Case, Coordinator, MekoMemoryStore, MemoryRecord  # noqa: E402
from auditmesh.llm import DeepSeekLogicReviewer, DoubaoInfoReviewer  # noqa: E402


class MockMekoHandler(BaseHTTPRequestHandler):
    """Minimal streamable-HTTP MCP server: initialize/tools/list/tools/call."""

    memories: list[str] = []

    def log_message(self, *args):  # keep test output clean
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method, rpc_id = body.get("method"), body.get("id")
        if method == "notifications/initialized":
            self.send_response(202)
            self.end_headers()
            return
        if method == "initialize":
            result = {"protocolVersion": "2025-03-26", "capabilities": {},
                      "serverInfo": {"name": "mock-meko", "version": "0"}}
        elif method == "tools/list":
            schema = {"type": "object", "properties": {
                "content": {"type": "string"}, "query": {"type": "string"},
                "datapack_id": {"type": "string"}, "limit": {"type": "integer"},
                "title": {"type": "string"}, "tags": {"type": "array"},
                "metadata": {"type": "object"}}}
            result = {"tools": [
                {"name": "memory_add", "inputSchema": schema},
                {"name": "memory_search", "inputSchema": schema},
            ]}
        elif method == "tools/call":
            params = body["params"]
            args = params.get("arguments", {})
            if params["name"] == "memory_add":
                type(self).memories.append(args["content"])
                text = "stored"
            else:  # memory_search: keyword match over stored contents
                terms = [t for t in args.get("query", "").lower().split()
                         if len(t) > 2 and "=" not in t]
                hits = [m for m in type(self).memories
                        if not terms or any(t in m.lower() for t in terms)]
                text = "\n".join(hits[: args.get("limit", 20)])
            result = {"content": [{"type": "text", "text": text}]}
        else:
            result = {}
        payload = json.dumps({"jsonrpc": "2.0", "id": rpc_id,
                              "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Mcp-Session-Id", "mock-session")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class MekoTransportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), MockMekoHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/mcp"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        MockMekoHandler.memories = []
        self.store = MekoMemoryStore(url=self.url, datapack_id="test-pack")

    def test_health_discovers_tools(self):
        health = self.store.health()
        self.assertEqual(health["tools"], ["memory_add", "memory_search"])

    def test_add_search_trace_round_trip(self):
        coord = Coordinator(self.store)
        case = Case("c1", "Reimburse cloud hosting", 120.0, "AcmeCloud",
                    "INV-100", ["invoice pdf", "bank statement"])
        out = coord.run_case(case)
        self.assertEqual(out["decision"], "approved")
        self.assertEqual([r.kind for r in self.store.trace("c1")],
                         ["evidence", "review", "review", "decision"])
        dup = coord.run_case(Case("c2", "Reimburse cloud hosting", 120.0,
                                  "AcmeCloud", "INV-100",
                                  ["invoice pdf", "bank statement"]))
        self.assertEqual(dup["decision"], "rejected")

    def test_correction_supersedes_on_recall(self):
        rec = self.store.add(MemoryRecord(
            "decision", "coordinator", "Decision: approved",
            "AcmeCloud invoice=INV-100 approved", case_id="c1"))
        self.store.add(MemoryRecord(
            "correction", "coordinator", "AcmeCloud suspended",
            "AcmeCloud invoices must be rejected", supersedes=rec.id))
        hits = self.store.search("AcmeCloud", kind="decision")
        self.assertEqual(hits, [])


def _fake_script(directory: str, name: str, body: str) -> str:
    path = Path(directory) / name
    path.write_text(body, encoding="utf-8")
    return str(path)


class LLMAdapterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.case = Case("c1", "Reimburse cloud hosting", 120.0, "AcmeCloud",
                         "INV-100", ["invoice pdf", "bank statement"])

    def tearDown(self):
        self.tmp.cleanup()

    def test_llm_flag_merges_and_notes_carry_provider(self):
        script = _fake_script(self.tmp.name, "fake.py",
                              'print(\'{"verdict": "flag", "notes": ["suspicious"]}\')\n')
        with mock.patch.dict(os.environ, {"AUDITMESH_DEEPSEEK_SCRIPT": script}):
            review = DeepSeekLogicReviewer().review(self.case, [])
        self.assertEqual(review.verdict, "flag")
        self.assertTrue(any(n.startswith("deepseek:") for n in review.notes))

    def test_llm_cannot_clear_deterministic_flag(self):
        script = _fake_script(self.tmp.name, "fake.py",
                              'print(\'{"verdict": "pass", "notes": ["looks fine"]}\')\n')
        thin = Case("c2", "Travel", 50.0, "RailCo", "INV-200", ["receipt"])
        with mock.patch.dict(os.environ, {"AUDITMESH_DOUBAO_SCRIPT": script}):
            review = DoubaoInfoReviewer().review(thin, [])
        self.assertEqual(review.verdict, "flag")  # missing evidence stands

    def test_failure_falls_back_to_deterministic(self):
        script = _fake_script(self.tmp.name, "boom.py",
                              'import sys; sys.exit(3)\n')
        with mock.patch.dict(os.environ, {"AUDITMESH_DEEPSEEK_SCRIPT": script}):
            review = DeepSeekLogicReviewer().review(self.case, [])
        self.assertEqual(review.verdict, "pass")
        self.assertTrue(any("deterministic fallback" in n for n in review.notes))

    def test_unparseable_reply_falls_back(self):
        script = _fake_script(self.tmp.name, "junk.py", 'print("no json here")\n')
        with mock.patch.dict(os.environ, {"AUDITMESH_DOUBAO_SCRIPT": script}):
            review = DoubaoInfoReviewer().review(self.case, [])
        self.assertEqual(review.verdict, "pass")
        self.assertTrue(any("deterministic fallback" in n for n in review.notes))


class MekoEnvelopeParseTest(unittest.TestCase):
    def test_parses_record_inside_escaped_json_envelope(self):
        # Meko Cloud returns {"results": [{"memory": "...AUDITMESH_RECORD {...}"}]}
        rec = MemoryRecord(kind="decision", agent="coordinator",
                           title="Decision: approved",
                           body="vendor=X invoice=INV-1", case_id="c1", tags=["x"])
        content = "[decision] t -- b\nAUDITMESH_RECORD " + json.dumps(rec.to_dict())
        envelope = json.dumps({"results": [{"memory": content, "score": 0.5}]})
        store = MekoMemoryStore(url="https://example.invalid/mcp")
        out = store._parse_records(envelope)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].id, rec.id)
        self.assertEqual(out[0].case_id, "c1")


if __name__ == "__main__":
    unittest.main()
