import hashlib
import json
import os
import tempfile
import unittest
from unittest import mock

import importlib.util
from pathlib import Path


def load_server():
    spec = importlib.util.spec_from_file_location(
        "training_server_for_test",
        Path(__file__).resolve().parents[1] / "training_server.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class GenerationDashboardTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_server()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old_base = self.mod.BASE
        self.old_data = self.mod.DATA
        self.old_experts = self.mod.EXPERTS_JSON
        self.addCleanup(setattr, self.mod, "BASE", self.old_base)
        self.addCleanup(setattr, self.mod, "DATA", self.old_data)
        self.addCleanup(setattr, self.mod, "EXPERTS_JSON", self.old_experts)
        self.mod.BASE = self.tmp.name
        self.mod.DATA = os.path.join(self.tmp.name, "data")
        os.makedirs(os.path.join(self.mod.DATA, "experts", "coding", "training_briefs"), exist_ok=True)
        self.mod.EXPERTS_JSON = os.path.join(self.mod.DATA, "experts.json")
        with open(self.mod.EXPERTS_JSON, "w", encoding="utf-8") as f:
            json.dump({"experts": [{"name": "coding", "enabled": True}]}, f)
        with open(os.path.join(self.mod.DATA, "experts", "coding", "training_briefs", "b1.md"), "w", encoding="utf-8") as f:
            f.write("Create exactly 12 complete coding pairs about x.\n")
        with open(os.path.join(self.mod.DATA, "experts", "coding", "dirty-data.txt"), "w", encoding="utf-8") as f:
            f.write("User: hi\nJoe: hello\n\n")

    def test_validate_name(self):
        self.assertTrue(self.mod._validate_expert_name("coding"))
        self.assertFalse(self.mod._validate_expert_name("../x"))
        self.assertFalse(self.mod._validate_expert_name(""))

    def test_list_briefs_and_target(self):
        briefs = self.mod._list_generation_briefs("coding")
        self.assertEqual(len(briefs), 1)
        self.assertEqual(briefs[0]["name"], "b1.md")
        p = os.path.join(self.mod.BASE, briefs[0]["path"])
        self.assertEqual(self.mod._parse_brief_target_pairs(p), 12)

    def test_review_state(self):
        state = self.mod._generation_review_state("coding")
        self.assertEqual(state["expert"], "coding")
        self.assertTrue(state["dirty_exists"])
        self.assertEqual(state["dirty_pairs"], 1)
        self.assertFalse(state["review_exists"])

    def test_review_sha_match_and_merge_ready(self):
        dirty = os.path.join(self.mod.DATA, "experts", "coding", "dirty-data.txt")
        with open(dirty, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        review = os.path.join(self.mod.DATA, "experts", "coding", "dirty-data.review.txt")
        with open(review, "w", encoding="utf-8") as f:
            f.write(f"Reviewer: test-agent\nSHA256: {digest}\n0:ACCEPT\n")
        state = self.mod._generation_review_state("coding")
        self.assertTrue(state["review"]["sha256_matches"])
        self.assertTrue(state["merge_ready"])

        with open(review, "w", encoding="utf-8") as f:
            f.write("Reviewer: test-agent\nSHA256: " + "0" * 64 + "\n0:ACCEPT\n")
        state = self.mod._generation_review_state("coding")
        self.assertFalse(state["review"]["sha256_matches"])
        self.assertFalse(state["merge_ready"])

    def test_start_rejects_bad_inputs(self):
        job, err = self.mod._start_generation_job({"expert": "coding", "briefs": []})
        self.assertIsNone(job)
        self.assertIn("brief", err)
        job, err = self.mod._start_generation_job({"expert": "../x", "briefs": ["b1.md"]})
        self.assertIsNone(job)
        self.assertIn("invalid expert", err)

    def test_start_job_with_mock_popen(self):
        lines = [
            "brief discovery\n",
            "12:34  ❗ API error | coding / b1.md - transient server error\n",
            "saving append: coding:b1.md: 1 blocks/2 pairs saved; 0 incomplete lines skipped\n",
            "target progress: coding / b1.md - pairs 2/12 (request 1/24) (+2 after append cutoff)\n",
        ]

        class FakeProc:
            pid = 4242
            def __init__(self, *a, **k):
                self.stdout = iter(lines)
                self._rc = None
            def poll(self):
                return self._rc
            def wait(self, timeout=None):
                self._rc = 0
                return 0
            def terminate(self):
                self._rc = -15
            def kill(self):
                self._rc = -9

        with mock.patch.object(self.mod.subprocess, "Popen", return_value=FakeProc()):
            job, err = self.mod._start_generation_job({
                "expert": "coding",
                "briefs": ["b1.md"],
                "model": "opencode/big-pickle",
                "transport": "opencode",
                "max_workers": "1",
                "target_pairs": 12,
            })
            self.assertIsNone(err)
            # The mocked worker can finish before this assertion runs.
            self.assertIn(job["status"], ("running", "completed"))
            # wait for worker thread
            for _ in range(200):
                with self.mod._gen_lock:
                    st = self.mod._gen_job["status"]
                if st != "running":
                    break
                import time; time.sleep(0.01)
            snap = self.mod._generation_job_snapshot(
                self.mod._gen_job, include_log=True, log_limit=50
            )
        self.assertEqual(snap["status"], "completed")
        self.assertEqual(snap["rc"], 0)
        self.assertTrue(any("pairs 2/12" in l for l in snap["log"]))
        self.assertEqual(snap["pairs_saved_total"], 2)
        self.assertEqual(snap["last_round_pairs"], 2)
        self.assertIn("API error", snap["last_error"])

    def tearDown(self):
        with self.mod._gen_lock:
            self.mod._gen_job = None

    def _fake_handler(self):
        handler = object.__new__(self.mod.TrainingHandler)
        captured = {}
        def fake_json(obj, code=200):
            captured["obj"] = obj
            captured["code"] = code
        handler._json = fake_json
        return handler, captured

    def test_handler_status_shape(self):
        handler, captured = self._fake_handler()
        handler._handle_generation_status("coding", include_log=False, log_limit=10)
        self.assertEqual(captured["code"], 200)
        self.assertTrue(captured["obj"]["ok"])
        self.assertIn("review_state", captured["obj"])

    def test_handler_briefs_shape(self):
        handler, captured = self._fake_handler()
        handler._handle_generation_briefs("coding")
        self.assertEqual(captured["code"], 200)
        briefs = captured["obj"]["briefs"]
        self.assertEqual(len(briefs), 1)
        self.assertEqual(briefs[0]["target_pairs"], 12)

    def test_handler_prep_uses_script(self):
        result = mock.Mock(returncode=0, stdout="ok", stderr="")
        handler, captured = self._fake_handler()
        with mock.patch.object(self.mod.subprocess, "run", return_value=result) as run:
            handler._handle_generation_prep({"expert": "coding"})
        cmd = run.call_args[0][0]
        self.assertIn("prep_data.py", cmd[1])
        self.assertIn("--name", cmd)
        self.assertIn("coding", cmd)
        self.assertEqual(captured["code"], 200)

    def test_handler_merge_passes_require_v2(self):
        result = mock.Mock(returncode=0, stdout="ok", stderr="")
        handler, captured = self._fake_handler()
        with mock.patch.object(self.mod.subprocess, "run", return_value=result) as run:
            handler._handle_generation_merge({"expert": "coding", "require_v2": True})
        cmd = run.call_args[0][0]
        self.assertIn("merge_dirty_data.py", cmd[1])
        self.assertIn("--require-v2", cmd)
        self.assertIn("coding", cmd)
        self.assertEqual(captured["code"], 200)

    def test_stop_no_running_job(self):
        with self.mod._gen_lock:
            self.mod._gen_job = None
        snap, err = self.mod._stop_generation_job()
        self.assertIsNone(snap)
        self.assertIn("no running", err)

    def test_stop_running_job(self):
        job = {"status": "running", "proc": None, "log_lines": [], "updated_at": 0}
        with self.mod._gen_lock:
            self.mod._gen_job = job
        snap, err = self.mod._stop_generation_job()
        self.assertIsNone(err)
        self.assertEqual(snap["status"], "stopping")


if __name__ == "__main__":
    unittest.main()
