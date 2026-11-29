"""Stage 6 tests: Judge Demo streaming API, .env.example completeness, and runtime compliance."""
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.main import (
    DemoFinishBody,
    DemoWordBody,
    api_demo_finish,
    api_demo_start,
    api_demo_word,
    app,
)
from evaluate import Tools
from rezolve_client import RezolveClient


class TestStage6DemoAndAudit(unittest.TestCase):
    def test_judge_demo_word_by_word_streaming_and_early_commit(self):
        start = api_demo_start()
        sid = start["session_id"]

        words = "I'm looking for black Pacevo running shoes size 9 under four thousand for the gym".split()
        committed_step = None
        committed_pid = None
        last_step = None
        for idx, w in enumerate(words, 1):
            res = api_demo_word(DemoWordBody(session_id=sid, word=w))
            last_step = res
            self.assertEqual(res["step"], idx)
            self.assertIn("filters", res)
            self.assertIn("confidence", res)
            self.assertIn("searches", res)
            if res["commit"]:
                committed_step = idx
                committed_pid = res["commit"]

        self.assertIsNotNone(committed_step, "Expected an early commit before request ended")
        self.assertLess(committed_step, len(words))
        self.assertEqual(committed_pid, "P0063")
        self.assertEqual(last_step["filters"]["category"], "running shoes")

        fin = api_demo_finish(DemoFinishBody(session_id=sid))
        self.assertEqual(fin["final_product_id"], "P0063")
        self.assertEqual(fin["product"]["product_id"], "P0063")
        self.assertGreaterEqual(fin["searches"], 1)

    def test_judge_demo_correction_flow(self):
        sid = api_demo_start()["session_id"]
        for w in "show me maroon size M, oops, XS Tanaro kurta max 1500".split():
            api_demo_word(DemoWordBody(session_id=sid, word=w))
        fin = api_demo_finish(DemoFinishBody(session_id=sid))
        self.assertEqual(fin["final_product_id"], "P0553")

    def test_agent_never_reads_dev_jsonl_and_counts_rezolve_searches(self):
        for fname in ("my_agent.py", "parser.py", "lexicon.py", "config.py", "rezolve_client.py"):
            src = (ROOT / fname).read_text(encoding="utf-8")
            self.assertNotIn("dev.jsonl", src, f"{fname} must never reference dev.jsonl")

        tools = Tools()
        client = RezolveClient(api_key="rk_demo_key", kb_id="kb_demo_id")
        fake_resp = {
            "results": [{"id": "P0063", "title": "Pacevo Drift", "brand": "Pacevo", "category": "running shoes", "colour": "black", "size": "9", "price": 3899}],
            "hitCount": 1,
            "hasMore": False,
        }
        with patch.object(client, "_request_json", return_value=fake_resp):
            hits, more, backend = client.search_with_fallback(tools, "black Pacevo running shoes", {"category": "running shoes"}, k=5)
            self.assertEqual(backend, "rezolve")
            self.assertEqual(tools.searches, 1)
            self.assertFalse(more)
            self.assertEqual(hits[0]["product_id"], "P0063")

    def test_env_example_and_docs_completeness(self):
        env_text = (ROOT / ".env.example").read_text(encoding="utf-8")
        defined_keys = {
            line.split("=", 1)[0].strip()
            for line in env_text.splitlines()
            if line.strip() and not line.strip().startswith("#") and "=" in line
        }
        code_keys = set()
        for py in ROOT.rglob("*.py"):
            if "__pycache__" in str(py) or "tests" in str(py):
                continue
            txt = py.read_text(encoding="utf-8")
            code_keys.update(re.findall(r'os\.environ(?:\.get)?\(\s*["\']([A-Z0-9_]+)["\']', txt))

        missing = code_keys - defined_keys
        self.assertEqual(missing, set(), f".env.example missing keys: {sorted(missing)}")

        route_paths = {r.path for r in app.routes}
        self.assertIn("/demo", route_paths)
        self.assertIn("/api/demo/start", route_paths)
        self.assertIn("/api/demo/word", route_paths)
        self.assertIn("/api/demo/finish", route_paths)

        html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Judge Demo Panel", html)
        self.assertIn("btn-demo-mic", html)

        arch = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8")
        for topic in ("Commit-or-Wait", "Confidence", "Correction", "Rezolve Labs", "Search-budget", "evaluate.py"):
            self.assertIn(topic, arch)


if __name__ == "__main__":
    unittest.main()
