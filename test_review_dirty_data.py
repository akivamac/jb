import hashlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import review_dirty_data
from review_dirty_data import (
    ReviewFormatError,
    ReviewHashMismatch,
    ReviewRunner,
    block_sha256,
    build_chunk_review_prompt,
    build_parser,
    combine_chunk_reviews,
    discover_review_targets,
    discover_targets,
    extract_review_text,
    make_block_chunks,
    parse_chunk_review_text,
    parse_review_text,
)


def fenced_review(reviewer, digest, verdicts, summary="Findings summary."):
    body = "\n".join([f"Reviewer: {reviewer}", f"SHA256: {digest}"] + list(verdicts))
    return f"{summary}\n\n```text\n{body}\n```\n"


def make_runner(require_v2=False, **kwargs):
    fields = {
        "model": "test-model",
        "fallback_model": None,
        "transport": None,
        "base_url": None,
        "require_v2": require_v2,
    }
    fields.update(kwargs)
    return ReviewRunner(SimpleNamespace(**fields), enter_queue=None)


class ReviewParsingTests(unittest.TestCase):
    def setUp(self):
        self.digest = hashlib.sha256(b"candidate bytes").hexdigest()

    def test_extract_review_text_from_fenced_block(self):
        response = (
            "Summary mentions block 1.\n\n"
            "```python\nprint('ignored')\n```\n\n"
            + fenced_review(
                "agent-one",
                self.digest,
                ["0:ACCEPT", "1:REJECT:incorrect fact"],
            )
        )
        extracted = extract_review_text(response)
        self.assertTrue(extracted.startswith("Reviewer: agent-one\n"))
        self.assertIn(f"SHA256: {self.digest}", extracted)
        self.assertIn("1:REJECT:incorrect fact", extracted)

    def test_extract_review_text_supports_unfenced_review(self):
        response = (
            "Findings: none.\n"
            f"Reviewer: agent-one\nSHA256: {self.digest}\n0:ACCEPT\n"
        )
        extracted = extract_review_text(response)
        self.assertEqual(
            extracted,
            f"Reviewer: agent-one\nSHA256: {self.digest}\n0:ACCEPT",
        )

    def test_parse_review_text_valid_with_reason_and_canonical_output(self):
        text = (
            f"Reviewer: agent-one\nSHA256: {self.digest}\n"
            "0:ACCEPT\n1:REJECT:wrong code   \n"
        )
        parsed = parse_review_text(text, self.digest, 2)
        self.assertEqual(parsed["reviewer"], "agent-one")
        self.assertEqual(parsed["sha256"], self.digest)
        self.assertEqual(parsed["verdicts"], {0: "ACCEPT", 1: "REJECT"})
        self.assertEqual(parsed["reasons"], {1: "wrong code"})
        self.assertEqual(
            parsed["text"],
            f"Reviewer: agent-one\nSHA256: {self.digest}\n"
            "0:ACCEPT\n1:REJECT:wrong code\n",
        )

    def test_parse_review_text_zero_block_file(self):
        parsed = parse_review_text(
            f"Reviewer: agent-one\nSHA256: {self.digest}\n",
            self.digest,
            0,
        )
        self.assertEqual(parsed["verdicts"], {})
        self.assertEqual(
            parsed["text"],
            f"Reviewer: agent-one\nSHA256: {self.digest}\n",
        )

    def test_parse_review_text_rejects_hash_mismatch(self):
        other_digest = hashlib.sha256(b"different bytes").hexdigest()
        text = f"Reviewer: agent-one\nSHA256: {other_digest}\n0:ACCEPT\n"
        with self.assertRaises(ReviewHashMismatch):
            parse_review_text(text, self.digest, 1)

    def test_parse_review_text_rejects_bad_hash_format(self):
        for bad in ("ABC", self.digest.upper(), "z" * 64):
            text = f"Reviewer: agent-one\nSHA256: {bad}\n0:ACCEPT\n"
            with self.assertRaises(ReviewFormatError):
                parse_review_text(text, self.digest, 1)

    def test_parse_review_text_requires_reviewer_and_sha(self):
        with self.assertRaises(ReviewFormatError):
            parse_review_text(f"SHA256: {self.digest}\n0:ACCEPT\n", self.digest, 1)
        with self.assertRaises(ReviewFormatError):
            parse_review_text("Reviewer: agent-one\n0:ACCEPT\n", self.digest, 1)
        with self.assertRaises(ReviewFormatError):
            parse_review_text(
                "Reviewer: \n" + f"SHA256: {self.digest}\n0:ACCEPT\n",
                self.digest,
                1,
            )

    def test_parse_review_text_per_block_verdict_validation(self):
        prefix = f"Reviewer: agent-one\nSHA256: {self.digest}\n"
        cases = [
            prefix + "0:ACCEPT\n0:REJECT:dup\n",          # duplicate
            prefix + "0:ACCEPT\n",                        # missing block 1
            prefix + "0:ACCEPT\n1:ACCEPT\n2:ACCEPT\n",   # extra block
            prefix + "1:ACCEPT\n0:ACCEPT\n",              # out of order
            prefix + "0:MAYBE\n",                         # invalid verdict
            prefix + "0:ACCEPT\nextra prose\n",          # extra line
            prefix + "0:ACCEPT\n\n1:ACCEPT\n",            # blank inside
        ]
        for text in cases:
            with self.subTest(text=text):
                with self.assertRaises(ReviewFormatError):
                    parse_review_text(text, self.digest, 2)

    def test_parse_review_text_rejects_missing_or_duplicate_metadata(self):
        with self.assertRaises(ReviewFormatError):
            parse_review_text(
                f"Reviewer: a\nReviewer: b\nSHA256: {self.digest}\n0:ACCEPT\n",
                self.digest,
                1,
            )
        with self.assertRaises(ReviewFormatError):
            parse_review_text(
                f"Reviewer: a\nSHA256: {self.digest}\nSHA256: {self.digest}\n0:ACCEPT\n",
                self.digest,
                1,
            )
        with self.assertRaises(ReviewFormatError):
            parse_review_text(
                f"SHA256: {self.digest}\nReviewer: a\n0:ACCEPT\n",
                self.digest,
                1,
            )


class BlockAndCandidateStateTests(unittest.TestCase):
    def test_parse_blocks_matches_merge_loader_boundaries(self):
        import merge_dirty_data
        sample = (
            "# header\n\n"
            "User: q1\nJoe: a1\n# continuation\n\n"
            "prev:\nJoe: old\nUser: no\ntrain:\nUser: q2\nJoe: a2\n\n"
            "User: q3\nJoe: a3\n"
        )
        self.assertEqual(
            review_dirty_data.parse_blocks(sample),
            merge_dirty_data.parse_blocks(sample),
        )
        self.assertEqual(len(review_dirty_data.parse_blocks(sample)), 3)

    def test_candidate_state_hashes_exact_bytes_and_counts_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            dirty = Path(temp) / "dirty-data.txt"
            raw = b"# comment\nUser: Q1?\nJoe: A1\n\nUser: Q2?\nJoe: A2\n"
            dirty.write_bytes(raw)
            state = review_dirty_data.read_candidate_state(dirty)
            self.assertEqual(state["digest"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(state["block_count"], 2)
            self.assertEqual(state["text"], raw.decode("utf-8"))

    def test_review_paths_and_write_guards(self):
        self.assertEqual(review_dirty_data.review_filename(False), "dirty-data.review.txt")
        self.assertEqual(review_dirty_data.review_filename(True), "dirty-data.review_v2.txt")
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "tree_train.txt"
            with self.assertRaises(ValueError):
                review_dirty_data.write_review_file(
                    target,
                    "Reviewer: a\nSHA256: " + "0" * 64 + "\n",
                )
            self.assertFalse(target.exists())


class ReviewWorkerTests(unittest.TestCase):
    def make_env(self, blocks_text, train_text="User: old?\nJoe: oldans\n"):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        expert_dir = root / "greeting"
        expert_dir.mkdir()
        dirty = expert_dir / "dirty-data.txt"
        dirty.write_text(blocks_text, encoding="utf-8")
        train = expert_dir / "greeting_train.txt"
        train.write_text(train_text, encoding="utf-8")
        return root, expert_dir, dirty, train

    def call_review(self, runner, root, expert="greeting", briefs=()):
        with patch.object(review_dirty_data, "EXPERTS_DIR", root), \
                patch.object(review_dirty_data, "CHECKPOINT_DIR",
                             root / "review-checkpoints"), \
                patch.object(review_dirty_data, "print_status"):
            return runner.review_expert(expert, briefs, "/usr/bin/opencode")

    def test_review_expert_writes_bound_verdicts_without_touching_train(self):
        blocks_text = "User: Q1?\nJoe: A1\n\nUser: Q2?\nJoe: A2\n"
        root, expert_dir, dirty, train = self.make_env(blocks_text)
        train_before = train.read_bytes()
        digest = hashlib.sha256(dirty.read_bytes()).hexdigest()
        runner = make_runner()
        prompts = []

        def response(prompt, on_content):
            prompts.append(prompt)
            on_content(
                fenced_review(
                    "agent-one",
                    digest,
                    ["0:ACCEPT", "1:REJECT:bad answer"],
                )
            )
            return {}

        with patch.object(runner, "request", side_effect=response):
            result = self.call_review(runner, root)

        self.assertTrue(result)
        review = expert_dir / "dirty-data.review.txt"
        self.assertEqual(
            review.read_text(encoding="utf-8"),
            f"Reviewer: agent-one\nSHA256: {digest}\n"
            "0:ACCEPT\n1:REJECT:bad answer\n",
        )
        self.assertFalse((expert_dir / "dirty-data.review_v2.txt").exists())
        self.assertEqual(train.read_bytes(), train_before)
        self.assertEqual(len(prompts), 1)
        self.assertIn("User: Q1?", prompts[0])
        self.assertIn(digest, prompts[0])
        self.assertIn("Candidate block count (merge-loader boundaries): 2", prompts[0])
        self.assertIn("primary review", prompts[0])

    def test_review_expert_rejects_output_bound_to_different_hash(self):
        blocks_text = "User: Q1?\nJoe: A1\n"
        root, expert_dir, _dirty, train = self.make_env(blocks_text)
        train_before = train.read_bytes()
        wrong_digest = hashlib.sha256(b"not the candidate").hexdigest()
        runner = make_runner()
        calls = []

        def response(_prompt, on_content):
            calls.append(1)
            on_content(
                fenced_review("agent-one", wrong_digest, ["0:ACCEPT"])
            )
            return {}

        with patch.object(runner, "request", side_effect=response), \
                patch.object(review_dirty_data, "MAX_INVALID_OUTPUT_ATTEMPTS", 1), \
                patch.object(review_dirty_data, "print_status") as status:
            with patch.object(review_dirty_data, "EXPERTS_DIR", root):
                result = runner.review_expert("greeting", [], "/usr/bin/opencode")

        self.assertFalse(result)
        self.assertEqual(len(calls), 1)
        self.assertFalse((expert_dir / "dirty-data.review.txt").exists())
        self.assertEqual(train.read_bytes(), train_before)
        self.assertIn("hash_mismatch", [call.args[0] for call in status.call_args_list])

    def test_candidate_change_during_review_retries_with_fresh_hash(self):
        old_text = "User: Old Q?\nJoe: Old A\n"
        new_text = "User: New Q?\nJoe: New A\n"
        root, expert_dir, dirty, train = self.make_env(old_text)
        old_digest = hashlib.sha256(dirty.read_bytes()).hexdigest()
        new_digest = hashlib.sha256(new_text.encode("utf-8")).hexdigest()
        runner = make_runner()
        prompts = []

        def response(prompt, on_content):
            prompts.append(prompt)
            if len(prompts) == 1:
                dirty.write_text(new_text, encoding="utf-8")
                on_content(fenced_review("agent-one", old_digest, ["0:ACCEPT"]))
            else:
                on_content(fenced_review("agent-one", new_digest, ["0:ACCEPT"]))
            return {}

        train_before = train.read_bytes()
        with patch.object(runner, "request", side_effect=response):
            result = self.call_review(runner, root)

        self.assertTrue(result)
        self.assertEqual(len(prompts), 2)
        self.assertNotIn("Old Q?", prompts[1])
        self.assertIn("New Q?", prompts[1])
        review = (expert_dir / "dirty-data.review.txt").read_text(encoding="utf-8")
        self.assertIn(new_digest, review)
        self.assertNotIn(old_digest, review)
        self.assertEqual(train.read_bytes(), train_before)

    def test_missing_verdict_rejects_output_without_writing(self):
        blocks_text = "User: Q1?\nJoe: A1\n\nUser: Q2?\nJoe: A2\n"
        root, expert_dir, dirty, _train = self.make_env(blocks_text)
        digest = hashlib.sha256(dirty.read_bytes()).hexdigest()
        runner = make_runner()

        def response(_prompt, on_content):
            on_content(fenced_review("agent-one", digest, ["0:ACCEPT"]))
            return {}

        with patch.object(runner, "request", side_effect=response), \
                patch.object(review_dirty_data, "MAX_INVALID_OUTPUT_ATTEMPTS", 1):
            result = self.call_review(runner, root)

        self.assertFalse(result)
        self.assertFalse((expert_dir / "dirty-data.review.txt").exists())

    def test_require_v2_writes_v2_only_with_independent_reviewer(self):
        blocks_text = "User: Q1?\nJoe: A1\n"
        root, expert_dir, dirty, train = self.make_env(blocks_text)
        digest = hashlib.sha256(dirty.read_bytes()).hexdigest()
        primary = expert_dir / "dirty-data.review.txt"
        primary_before = f"Reviewer: agent-one\nSHA256: {digest}\n0:ACCEPT\n"
        primary.write_text(primary_before, encoding="utf-8")
        train_before = train.read_bytes()
        runner = make_runner(require_v2=True)

        def same_reviewer_response(_prompt, on_content):
            on_content(fenced_review("agent-one", digest, ["0:ACCEPT"]))
            return {}

        with patch.object(runner, "request", side_effect=same_reviewer_response), \
                patch.object(review_dirty_data, "MAX_INVALID_OUTPUT_ATTEMPTS", 1):
            self.assertFalse(self.call_review(runner, root))
        self.assertFalse((expert_dir / "dirty-data.review_v2.txt").exists())
        self.assertEqual(primary.read_text(encoding="utf-8"), primary_before)

        prompts = []

        def independent_response(prompt, on_content):
            prompts.append(prompt)
            on_content(
                fenced_review(
                    "agent-two",
                    digest,
                    ["0:ACCEPT"],
                    summary="Independent second review.",
                )
            )
            return {}

        with patch.object(runner, "request", side_effect=independent_response):
            self.assertTrue(self.call_review(runner, root))

        v2 = expert_dir / "dirty-data.review_v2.txt"
        self.assertTrue(v2.exists())
        self.assertEqual(
            v2.read_text(encoding="utf-8"),
            f"Reviewer: agent-two\nSHA256: {digest}\n0:ACCEPT\n",
        )
        self.assertEqual(primary.read_text(encoding="utf-8"), primary_before)
        self.assertEqual(train.read_bytes(), train_before)
        self.assertIn("independent second review", prompts[0])
        self.assertIn("agent-one", prompts[0])

    def test_missing_dirty_data_fails_without_writing_review(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        (root / "greeting").mkdir()
        runner = make_runner()
        self.assertFalse(self.call_review(runner, root, "greeting"))
        self.assertFalse((root / "greeting" / "dirty-data.review.txt").exists())

    def test_invalid_then_valid_output_retries_without_duplicate_verdicts(self):
        blocks_text = "User: Q1?\nJoe: A1\n\nUser: Q2?\nJoe: A2\n"
        root, expert_dir, dirty, _train = self.make_env(blocks_text)
        digest = hashlib.sha256(dirty.read_bytes()).hexdigest()
        runner = make_runner()
        calls = []

        def response(_prompt, on_content):
            calls.append(1)
            if len(calls) == 1:
                on_content(fenced_review("agent-one", digest, ["0:ACCEPT"]))
            else:
                on_content(fenced_review(
                    "agent-one", digest, ["0:ACCEPT", "1:REJECT:bad"], summary=""
                ))
            return {}

        with patch.object(runner, "request", side_effect=response):
            self.assertTrue(self.call_review(runner, root))
        self.assertEqual(len(calls), 2)
        self.assertEqual(
            (expert_dir / "dirty-data.review.txt").read_text(encoding="utf-8"),
            f"Reviewer: agent-one\nSHA256: {digest}\n"
            "0:ACCEPT\n1:REJECT:bad\n",
        )

    def test_successful_single_request_review_clears_checkpoints(self):
        blocks_text = "User: Q1?\nJoe: A1\n"
        root, expert_dir, dirty, _train = self.make_env(blocks_text)
        digest = hashlib.sha256(dirty.read_bytes()).hexdigest()
        checkpoint_dir = root / "review-checkpoints"
        checkpoint_dir.mkdir()
        stale = checkpoint_dir / "greeting.dirty-data.review.txt.old.json"
        stale.write_text("{}", encoding="utf-8")
        runner = make_runner()

        def response(_prompt, on_content):
            on_content(fenced_review("agent-one", digest, ["0:ACCEPT"]))
            return {}

        with patch.object(runner, "request", side_effect=response):
            self.assertTrue(self.call_review(runner, root))
        self.assertFalse(stale.exists())


class ChunkedReviewTests(unittest.TestCase):
    def setUp(self):
        self.digest = hashlib.sha256(b"candidate bytes").hexdigest()

    def make_env(self, block_count, max_blocks_per_request=2, chunk_workers=1):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        expert_dir = root / "coding"
        expert_dir.mkdir()
        blocks = [
            f"User: Q{index}?\nJoe: A{index}" for index in range(block_count)
        ]
        dirty = expert_dir / "dirty-data.txt"
        dirty.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
        digest = hashlib.sha256(dirty.read_bytes()).hexdigest()
        runner = make_runner(
            max_blocks_per_request=max_blocks_per_request,
            chunk_workers=chunk_workers,
        )
        return root, expert_dir, dirty, digest, runner

    def call_review(self, runner, root, expert="coding", briefs=()):
        with patch.object(review_dirty_data, "EXPERTS_DIR", root), \
                patch.object(review_dirty_data, "CHECKPOINT_DIR",
                             root / "review-checkpoints"), \
                patch.object(review_dirty_data, "print_status"):
            return runner.review_expert(expert, briefs, "/usr/bin/opencode")

    def test_make_block_chunks_preserves_global_indices_and_hashes(self):
        blocks = [[f"User: Q{i}?", f"Joe: A{i}"] for i in range(5)]
        chunks = make_block_chunks(blocks, 2)
        self.assertEqual([list(c["indices"]) for c in chunks],
                         [[0, 1], [2, 3], [4]])
        self.assertEqual(chunks[1]["blocks"][0][0], 2)
        self.assertEqual(block_sha256(blocks[2]), block_sha256(["User: Q2?", "Joe: A2"]))
        with self.assertRaises(ValueError):
            make_block_chunks(blocks, 0)

    def test_chunk_prompt_contains_only_subset_indices_and_hashes(self):
        blocks = [[f"User: Q{i}?", f"Joe: A{i}"] for i in range(5)]
        chunks = make_block_chunks(blocks, 2)
        prompt = build_chunk_review_prompt(
            "coding", [], chunks[1], 2, 3, self.digest, 5,
        )
        self.assertIn("chunk 2 of 3", prompt)
        self.assertIn("indices 2-3", prompt)
        self.assertIn("BLOCK 2 | sha256=" + block_sha256(blocks[2]), prompt)
        self.assertIn("BLOCK 3 | sha256=" + block_sha256(blocks[3]), prompt)
        self.assertIn("User: Q2?", prompt)
        self.assertNotIn("User: Q0?", prompt)
        self.assertNotIn("User: Q4?", prompt)
        self.assertIn(self.digest, prompt)

    def test_parse_chunk_review_validates_subset(self):
        text = (
            f"Reviewer: agent-one\nSHA256: {self.digest}\n"
            "2:ACCEPT\n3:REJECT:bad answer\n"
        )
        parsed = parse_chunk_review_text(text, self.digest, (2, 3))
        self.assertEqual(parsed["verdicts"], {2: "ACCEPT", 3: "REJECT"})
        self.assertEqual(parsed["reasons"], {3: "bad answer"})
        bad_cases = [
            f"Reviewer: a\nSHA256: {self.digest}\n2:ACCEPT\n",
            f"Reviewer: a\nSHA256: {self.digest}\n2:ACCEPT\n2:REJECT:dup\n",
            f"Reviewer: a\nSHA256: {self.digest}\n0:ACCEPT\n2:ACCEPT\n3:ACCEPT\n",
            f"Reviewer: a\nSHA256: {self.digest}\n3:ACCEPT\n2:ACCEPT\n",
        ]
        for text in bad_cases:
            with self.subTest(text=text):
                with self.assertRaises(ReviewFormatError):
                    parse_chunk_review_text(text, self.digest, (2, 3))

    def test_combine_chunk_reviews_merges_global_verdicts_and_rejects_bad_coverage(self):
        results = [
            parse_chunk_review_text(
                f"Reviewer: agent-one\nSHA256: {self.digest}\n"
                "0:ACCEPT\n1:REJECT:wrong\n",
                self.digest, (0, 1),
            ),
            parse_chunk_review_text(
                f"Reviewer: agent-one\nSHA256: {self.digest}\n2:ACCEPT\n",
                self.digest, (2,),
            ),
        ]
        combined = combine_chunk_reviews(results, self.digest, 3)
        self.assertEqual(combined["verdicts"],
                         {0: "ACCEPT", 1: "REJECT", 2: "ACCEPT"})
        self.assertEqual(
            combined["text"],
            f"Reviewer: agent-one\nSHA256: {self.digest}\n"
            "0:ACCEPT\n1:REJECT:wrong\n2:ACCEPT\n",
        )
        duplicate = dict(results[0])
        duplicate["verdicts"] = {0: "ACCEPT", 1: "REJECT"}
        duplicate["reasons"] = {1: "wrong"}
        with self.assertRaises(ReviewFormatError):
            combine_chunk_reviews([results[0], results[0]], self.digest, 3)
        with self.assertRaises(ReviewFormatError):
            combine_chunk_reviews([results[0]], self.digest, 3)
        wrong_digest = dict(results[0])
        wrong_digest["sha256"] = hashlib.sha256(b"other").hexdigest()
        with self.assertRaises(ReviewHashMismatch):
            combine_chunk_reviews([wrong_digest], self.digest, 2)

    def test_chunked_review_expert_merges_verdicts_and_binds_hash(self):
        root, expert_dir, _dirty, digest, runner = self.make_env(5, 2)
        prompts = []

        def response(prompt, on_content):
            prompts.append(prompt)
            number = len(prompts)
            if number == 1:
                verdicts = ["0:ACCEPT", "1:REJECT:bad"]
            elif number == 2:
                verdicts = ["2:ACCEPT", "3:ACCEPT"]
            else:
                verdicts = ["4:REJECT:unsafe"]
            on_content(fenced_review("agent-one", digest, verdicts, summary=""))
            return {}

        with patch.object(runner, "request", side_effect=response):
            result = self.call_review(runner, root)

        self.assertTrue(result)
        review = expert_dir / "dirty-data.review.txt"
        self.assertEqual(
            review.read_text(encoding="utf-8"),
            f"Reviewer: agent-one\nSHA256: {digest}\n"
            "0:ACCEPT\n1:REJECT:bad\n2:ACCEPT\n3:ACCEPT\n4:REJECT:unsafe\n",
        )
        self.assertEqual(len(prompts), 3)
        self.assertIn("User: Q0?", prompts[0])
        self.assertNotIn("User: Q2?", prompts[0])
        self.assertIn("User: Q2?", prompts[1])
        self.assertIn("User: Q4?", prompts[2])
        self.assertNotIn("User: Q0?", prompts[2])
        self.assertTrue((expert_dir / "coding_train.txt").exists() is False)

    def test_chunked_review_rejects_missing_and_duplicate_blocks(self):
        for label, first_verdicts in (
            ("missing", ["0:ACCEPT"]),
            ("duplicate", ["0:ACCEPT", "0:REJECT:dup"]),
        ):
            with self.subTest(label=label):
                root, expert_dir, _dirty, digest, runner = self.make_env(3, 2)
                calls = []

                def response(_prompt, on_content):
                    calls.append(1)
                    on_content(fenced_review("agent-one", digest, first_verdicts))
                    return {}

                with patch.object(runner, "request", side_effect=response), \
                        patch.object(review_dirty_data, "MAX_INVALID_OUTPUT_ATTEMPTS", 1):
                    result = self.call_review(runner, root)
                self.assertFalse(result)
                self.assertFalse((expert_dir / "dirty-data.review.txt").exists())
                self.assertGreaterEqual(len(calls), 1)

    def test_chunked_review_rejects_wrong_hash_chunk(self):
        root, expert_dir, _dirty, _digest, runner = self.make_env(3, 2)
        wrong_digest = hashlib.sha256(b"wrong").hexdigest()

        def response(_prompt, on_content):
            on_content(fenced_review("agent-one", wrong_digest, ["0:ACCEPT", "1:ACCEPT"]))
            return {}

        with patch.object(runner, "request", side_effect=response), \
                patch.object(review_dirty_data, "MAX_INVALID_OUTPUT_ATTEMPTS", 1):
            result = self.call_review(runner, root)
        self.assertFalse(result)
        self.assertFalse((expert_dir / "dirty-data.review.txt").exists())

    def test_cli_parser_accepts_max_blocks_per_request(self):
        parser = build_parser()
        args = parser.parse_args([])
        self.assertEqual(args.max_blocks_per_request, 40)
        self.assertEqual(args.chunk_workers, 2)
        self.assertEqual(
            parser.parse_args(["--max-blocks-per-request", "7"]).max_blocks_per_request,
            7,
        )
        self.assertEqual(
            parser.parse_args(["--chunk-workers", "3"]).chunk_workers, 3
        )
        with self.assertRaises(SystemExit):
            parser.parse_args(["--max-blocks-per-request", "0"])
        with self.assertRaises(SystemExit):
            parser.parse_args(["--chunk-workers", "0"])

    def prompt_indices(self, prompt):
        import re
        match = re.search(
            r"indices (\d+)-(\d+) \(([\d, ]+)\)", prompt
        )
        self.assertIsNotNone(match)
        return [int(part) for part in match.group(3).split(",")]

    def test_chunked_review_runs_chunks_in_parallel_with_deterministic_merge(self):
        import threading
        import time
        root, expert_dir, _dirty, digest, runner = self.make_env(
            6, 2, chunk_workers=2
        )
        lock = threading.Lock()
        active = {"now": 0, "max": 0}
        prompts = []

        def response(prompt, on_content):
            with lock:
                prompts.append(prompt)
                active["now"] += 1
                active["max"] = max(active["max"], active["now"])
            indices = self.prompt_indices(prompt)
            time.sleep(0.05)
            verdicts = [
                f"{index}:{'REJECT:bad' if index == 3 else 'ACCEPT'}"
                for index in indices
            ]
            on_content(fenced_review("agent-one", digest, verdicts, summary=""))
            with lock:
                active["now"] -= 1
            return {}

        with patch.object(runner, "request", side_effect=response):
            result = self.call_review(runner, root)

        self.assertTrue(result)
        self.assertGreaterEqual(active["max"], 2)
        review = (expert_dir / "dirty-data.review.txt").read_text(encoding="utf-8")
        expected = [
            f"Reviewer: agent-one", f"SHA256: {digest}",
            "0:ACCEPT", "1:ACCEPT", "2:ACCEPT", "3:REJECT:bad",
            "4:ACCEPT", "5:ACCEPT",
        ]
        self.assertEqual(review, "\n".join(expected) + "\n")
        self.assertEqual(
            sorted(self.prompt_indices(prompt) for prompt in prompts),
            [[0, 1], [2, 3], [4, 5]],
        )

    def test_chunked_review_one_failed_chunk_fails_cleanly_and_keeps_cache(self):
        root, expert_dir, _dirty, digest, runner = self.make_env(
            6, 2, chunk_workers=2
        )

        def response(prompt, on_content):
            indices = self.prompt_indices(prompt)
            if 2 in indices:
                on_content(fenced_review("agent-one", digest, ["2:ACCEPT"]))
            else:
                on_content(fenced_review(
                    "agent-one", digest,
                    [f"{index}:ACCEPT" for index in indices], summary="",
                ))
            return {}

        with patch.object(runner, "request", side_effect=response), \
                patch.object(review_dirty_data, "MAX_INVALID_OUTPUT_ATTEMPTS", 1):
            result = self.call_review(runner, root)
        self.assertFalse(result)
        self.assertFalse((expert_dir / "dirty-data.review.txt").exists())
        cache_files = list((root / "review-checkpoints").glob("*.json"))
        self.assertGreaterEqual(len(cache_files), 1)

    def test_chunked_review_stale_candidate_refreshes_hash_and_blocks(self):
        root, expert_dir, dirty, old_digest, runner = self.make_env(
            3, 2, chunk_workers=1
        )
        new_text = (
            "User: New Q0?\nJoe: New A0\n\n"
            "User: New Q1?\nJoe: New A1\n\n"
            "User: New Q2?\nJoe: New A2\n"
        )
        new_digest = hashlib.sha256(new_text.encode("utf-8")).hexdigest()
        prompts = []

        def response(prompt, on_content):
            prompts.append(prompt)
            if old_digest in prompt:
                dirty.write_text(new_text, encoding="utf-8")
                on_content(fenced_review(
                    "agent-one", old_digest, ["0:ACCEPT", "1:ACCEPT"]
                ))
            else:
                indices = self.prompt_indices(prompt)
                on_content(fenced_review(
                    "agent-one", new_digest,
                    [f"{index}:ACCEPT" for index in indices], summary="",
                ))
            return {}

        with patch.object(runner, "request", side_effect=response):
            self.assertTrue(self.call_review(runner, root))
        old_prompts = [prompt for prompt in prompts if old_digest in prompt]
        new_prompts = [prompt for prompt in prompts if new_digest in prompt]
        self.assertTrue(old_prompts)
        self.assertEqual(
            sorted(self.prompt_indices(prompt) for prompt in new_prompts),
            [[0, 1], [2]],
        )
        self.assertTrue(any("New Q0?" in prompt for prompt in new_prompts))
        review = (expert_dir / "dirty-data.review.txt").read_text(encoding="utf-8")
        self.assertEqual(
            review,
            f"Reviewer: agent-one\nSHA256: {new_digest}\n"
            "0:ACCEPT\n1:ACCEPT\n2:ACCEPT\n",
        )

    def test_chunked_resume_rejects_mismatched_or_malformed_checkpoints(self):
        for label, mutate in (
            ("payload-digest", lambda data, wrong: data.update(digest=wrong)),
            ("stated-sha", lambda data, wrong: data.update(sha256=wrong)),
            ("extra-verdict", lambda data, wrong: data["verdicts"].update({"9": "ACCEPT"})),
        ):
            with self.subTest(label=label):
                root, expert_dir, _dirty, digest, runner = self.make_env(
                    4, 2, chunk_workers=1
                )
                wrong = hashlib.sha256(b"wrong").hexdigest()
                checkpoint_dir = root / "review-checkpoints"
                checkpoint_dir.mkdir()
                payload = {
                    "version": review_dirty_data.CHECKPOINT_VERSION,
                    "expert": "coding",
                    "output_name": "dirty-data.review.txt",
                    "digest": digest,
                    "max_blocks": 2,
                    "chunk_number": 1,
                    "indices": [0, 1],
                    "reviewer": "agent-one",
                    "sha256": digest,
                    "verdicts": {"0": "ACCEPT", "1": "ACCEPT"},
                    "reasons": {},
                }
                mutate(payload, wrong)
                with patch.object(review_dirty_data, "CHECKPOINT_DIR",
                                  checkpoint_dir):
                    path = review_dirty_data.checkpoint_file_path(
                        "coding", "dirty-data.review.txt", digest, 2, 1
                    )
                path.write_text(json.dumps(payload), encoding="utf-8")
                prompts = []

                def response(prompt, on_content):
                    prompts.append(prompt)
                    indices = self.prompt_indices(prompt)
                    on_content(fenced_review(
                        "agent-one", digest,
                        [f"{index}:ACCEPT" for index in indices], summary="",
                    ))
                    return {}

                with patch.object(runner, "request", side_effect=response):
                    self.assertTrue(self.call_review(runner, root))
                self.assertEqual(
                    sorted(self.prompt_indices(prompt) for prompt in prompts),
                    [[0, 1], [2, 3]],
                )

    def test_chunked_v2_resume_discards_checkpoint_from_primary_reviewer(self):
        root, expert_dir, _dirty, digest, _runner = self.make_env(
            4, 2, chunk_workers=1
        )
        primary = expert_dir / "dirty-data.review.txt"
        primary.write_text(
            f"Reviewer: agent-one\nSHA256: {digest}\n"
            + "".join(f"{index}:ACCEPT\n" for index in range(4)),
            encoding="utf-8",
        )
        blocks = [
            [f"User: Q{index}?", f"Joe: A{index}"] for index in range(4)
        ]
        chunk = make_block_chunks(blocks, 2)[0]
        parsed_chunk = parse_chunk_review_text(
            f"Reviewer: agent-one\nSHA256: {digest}\n0:ACCEPT\n1:ACCEPT\n",
            digest,
            chunk["indices"],
        )
        with patch.object(review_dirty_data, "CHECKPOINT_DIR",
                          root / "review-checkpoints"):
            review_dirty_data.save_chunk_checkpoint(
                "coding", "dirty-data.review_v2.txt", digest, 2, 1,
                chunk, parsed_chunk,
            )
        v2_runner = make_runner(
            require_v2=True, max_blocks_per_request=2, chunk_workers=1
        )
        prompts = []

        def response(prompt, on_content):
            prompts.append(prompt)
            indices = self.prompt_indices(prompt)
            on_content(fenced_review(
                "agent-two", digest,
                [f"{index}:ACCEPT" for index in indices], summary="",
            ))
            return {}

        with patch.object(v2_runner, "request", side_effect=response):
            self.assertTrue(self.call_review(v2_runner, root))
        self.assertEqual(
            sorted(self.prompt_indices(prompt) for prompt in prompts),
            [[0, 1], [2, 3]],
        )
        v2 = (expert_dir / "dirty-data.review_v2.txt").read_text(encoding="utf-8")
        self.assertTrue(v2.startswith("Reviewer: agent-two\n"))

    def test_chunked_review_checkpoint_resume_and_cleanup(self):
        root, expert_dir, _dirty, digest, runner = self.make_env(
            4, 2, chunk_workers=1
        )
        first_prompts = []

        def failing_second_chunk(prompt, on_content):
            first_prompts.append(prompt)
            indices = self.prompt_indices(prompt)
            if 2 in indices:
                on_content(fenced_review("agent-one", digest, ["2:ACCEPT"]))
            else:
                on_content(fenced_review(
                    "agent-one", digest,
                    [f"{index}:ACCEPT" for index in indices], summary="",
                ))
            return {}

        with patch.object(runner, "request", side_effect=failing_second_chunk), \
                patch.object(review_dirty_data, "MAX_INVALID_OUTPUT_ATTEMPTS", 1):
            self.assertFalse(self.call_review(runner, root))
        self.assertEqual(len(first_prompts), 2)
        cache_files = list((root / "review-checkpoints").glob("*.json"))
        self.assertEqual(len(cache_files), 1)
        self.assertFalse((expert_dir / "dirty-data.review.txt").exists())

        resumed_prompts = []

        def resumed_response(prompt, on_content):
            resumed_prompts.append(prompt)
            indices = self.prompt_indices(prompt)
            self.assertEqual(indices, [2, 3])
            on_content(fenced_review(
                "agent-one", digest,
                ["2:ACCEPT", "3:REJECT:bad"], summary="",
            ))
            return {}

        second_runner = make_runner(
            max_blocks_per_request=2, chunk_workers=1
        )
        with patch.object(second_runner, "request", side_effect=resumed_response):
            self.assertTrue(self.call_review(second_runner, root))
        self.assertEqual(len(resumed_prompts), 1)
        review = (expert_dir / "dirty-data.review.txt").read_text(encoding="utf-8")
        self.assertEqual(
            review,
            f"Reviewer: agent-one\nSHA256: {digest}\n"
            "0:ACCEPT\n1:ACCEPT\n2:ACCEPT\n3:REJECT:bad\n",
        )
        self.assertEqual(
            list((root / "review-checkpoints").glob("*.json")), []
        )


class ApiRetryTests(unittest.TestCase):
    def setUp(self):
        self.digest = hashlib.sha256(b"candidate bytes").hexdigest()

    def make_env(self, block_count=4):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        expert_dir = root / "coding"
        expert_dir.mkdir()
        blocks = [f"User: Q{i}?\nJoe: A{i}" for i in range(block_count)]
        dirty = expert_dir / "dirty-data.txt"
        dirty.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
        digest = hashlib.sha256(dirty.read_bytes()).hexdigest()
        runner = make_runner(max_blocks_per_request=2, chunk_workers=1)
        runner.enter_queue = SimpleNamespace(
            wait_enter_or_seconds=lambda *_args, **_kwargs: False
        )
        return root, expert_dir, digest, runner

    def call_review(self, runner, root):
        with patch.object(review_dirty_data, "EXPERTS_DIR", root), \
                patch.object(review_dirty_data, "CHECKPOINT_DIR",
                             root / "review-checkpoints"), \
                patch.object(review_dirty_data, "print_status"), \
                patch.object(review_dirty_data, "probe_internet", return_value=True):
            return runner.review_expert("coding", (), "/usr/bin/opencode")

    @staticmethod
    def prompt_indices(prompt):
        return [int(index) for index in
                re.findall(r"^===== BEGIN BLOCK (\d+) ", prompt, re.M)]

    def test_502_transient_retry_succeeds_without_duplicate_verdicts(self):
        root, expert_dir, digest, runner = self.make_env()
        attempts = {}

        def response(prompt, on_content):
            indices = self.prompt_indices(prompt)
            key = tuple(indices)
            attempts[key] = attempts.get(key, 0) + 1
            if key == (2, 3) and attempts[key] == 1:
                # A partial response before the transient failure must be discarded.
                on_content(fenced_review(
                    "agent-one", digest, ["2:REJECT:partial"], summary=""
                ))
                raise review_dirty_data.ApiError(
                    0, "Provider request failed with HTTP 502 "
                       "(POST https://example.test/v1/chat/completions)"
                )
            verdicts = [
                f"{index}:{'REJECT:bad' if index == 3 else 'ACCEPT'}"
                for index in indices
            ]
            on_content(fenced_review("agent-one", digest, verdicts, summary=""))
            return {}

        with patch.object(runner, "request", side_effect=response), \
                patch.object(review_dirty_data, "TRANSIENT_WAIT_SCHEDULE", [0]), \
                patch.object(review_dirty_data, "MAX_API_ERROR_RETRIES", 5):
            self.assertTrue(self.call_review(runner, root))

        self.assertEqual(attempts, {(0, 1): 1, (2, 3): 2})
        review = (expert_dir / "dirty-data.review.txt").read_text(encoding="utf-8")
        self.assertEqual(
            review,
            f"Reviewer: agent-one\nSHA256: {digest}\n"
            "0:ACCEPT\n1:ACCEPT\n2:ACCEPT\n3:REJECT:bad\n",
        )
        self.assertEqual(
            list((root / "review-checkpoints").glob("*.json")), []
        )

    def test_502_retries_exhaust_with_clear_failure_and_no_review_write(self):
        root, expert_dir, _digest, runner = self.make_env(block_count=2)
        calls = []

        def response(prompt, on_content):
            calls.append(prompt)
            raise review_dirty_data.ApiError(
                502, "Bad Gateway"
            )

        statuses = []
        with patch.object(runner, "request", side_effect=response), \
                patch.object(review_dirty_data, "TRANSIENT_WAIT_SCHEDULE",
                             [0, 0, 0, 0, 0]), \
                patch.object(review_dirty_data, "MAX_API_ERROR_RETRIES", 5), \
                patch.object(review_dirty_data, "print_status",
                             side_effect=lambda state, detail, indent=0:
                             statuses.append((state, detail))), \
                patch.object(review_dirty_data, "probe_internet", return_value=True):
            with patch.object(review_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(review_dirty_data, "CHECKPOINT_DIR",
                                 root / "review-checkpoints"):
                self.assertFalse(
                    runner.review_expert("coding", (), "/usr/bin/opencode")
                )

        self.assertEqual(len(calls), 6)
        self.assertFalse((expert_dir / "dirty-data.review.txt").exists())
        self.assertEqual(
            list((root / "review-checkpoints").glob("*.json")), []
        )
        failed = [detail for state, detail in statuses if state == "review_failed"]
        self.assertTrue(failed)
        self.assertTrue(any(
            "giving up after 5 API error retries" in detail for detail in failed
        ))

    def test_transient_classification_covers_504_model_unavailable_and_bounded_retries(self):
        runner = make_runner()
        cases = [
            review_dirty_data.ApiError(504, "Gateway Timeout"),
            review_dirty_data.ApiError(0, "Provider request failed with HTTP 503"),
            review_dirty_data.ApiError(0, "model unavailable, try again"),
            review_dirty_data.ApiError(0, "network timeout while reading response"),
        ]
        with patch.object(review_dirty_data, "print_status"):
            for exc in cases:
                runner.transient_attempt = 0
                action, wait_seconds = runner.retry_for_api_error(exc, "coding")
                self.assertEqual(action, "wait_server", exc.detail)
                self.assertGreaterEqual(wait_seconds, 0)
            runner.transient_attempt = 0
            actions = []
            for _ in range(len(review_dirty_data.TRANSIENT_WAIT_SCHEDULE) + 1):
                action, wait_seconds = runner.retry_for_api_error(
                    review_dirty_data.ApiError(502, "Bad Gateway"), "coding"
                )
                actions.append((action, wait_seconds))
        self.assertEqual(actions[-1], ("stop", 0))
        self.assertTrue(all(action == "wait_server"
                            for action, _wait in actions[:-1]))


class TransportTests(unittest.TestCase):
    def test_opencode_transport_streams_json_text_events(self):
        class FakeProcess:
            def __init__(self):
                class FakeStdin(io.StringIO):
                    def close(self):
                        self.value = self.getvalue()
                        super().close()

                self.stdin = FakeStdin()
                self.stdout = io.StringIO(
                    json.dumps({
                        "type": "text",
                        "part": {"text": "Reviewer: agent\nSHA256: " + "0" * 64},
                    }) + "\n"
                )
                self.stderr = io.StringIO()

            def wait(self, timeout=None):
                return 0

            def poll(self):
                return 0

        runner = make_runner()
        runner.cli_path = "/usr/bin/opencode"
        received = []
        process = FakeProcess()
        with patch.object(review_dirty_data.subprocess, "Popen",
                          return_value=process) as popen:
            runner.request("review prompt", received.append)

        command = popen.call_args.args[0]
        self.assertIn("run", command)
        self.assertIn("--agent", command)
        self.assertEqual(command[command.index("--agent") + 1], "dirty-data-review")
        self.assertNotIn("--auto", command)
        self.assertIn("opencode/test-model", command)
        self.assertEqual(process.stdin.value, "review prompt")
        self.assertEqual(received, ["Reviewer: agent\nSHA256: " + "0" * 64])

    def test_opencode_transport_times_out_hanging_cli(self):
        import threading

        class HangingProcess:
            def __init__(self):
                self.killed = threading.Event()
                self.stdin = io.StringIO()
                self.stderr = io.StringIO()
                self.stdout = self._lines()

            def _lines(self):
                self.killed.wait(5)
                if False:
                    yield ""

            def kill(self):
                self.killed.set()

            def wait(self, timeout=None):
                self.killed.wait(timeout or 5)
                return -9

            def poll(self):
                return 0 if self.killed.is_set() else None

        runner = make_runner()
        runner.cli_path = "/usr/bin/opencode"
        process = HangingProcess()
        with patch.object(review_dirty_data.subprocess, "Popen",
                          return_value=process), \
                patch.object(review_dirty_data, "CLI_TIMEOUT_SECONDS", 0.05):
            with self.assertRaises(review_dirty_data.ApiError) as caught:
                runner.request("review prompt", lambda _chunk: None)
        self.assertIn("timed out", caught.exception.detail)

    def test_openai_transport_builds_streaming_payload(self):
        class FakeResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def __iter__(self):
                return iter([
                    b'data: {"choices":[{"delta":{"content":"Reviewer: agent\\n"}}]}\n',
                    b'data: {"choices":[{"delta":{"content":"SHA256: ' + b"0" * 64 + b'"}}]}\n',
                    b"data: [DONE]\n",
                ])

        runner = make_runner(
            transport="openai",
            base_url="https://example.test/v1",
            api_key="test-key",
        )
        runner.api_key = "test-key"
        received = []
        with patch.object(review_dirty_data.urllib_request, "urlopen",
                          return_value=FakeResponse()) as urlopen:
            runner.request("review prompt", received.append)

        req = urlopen.call_args.args[0]
        self.assertEqual(req.full_url, "https://example.test/v1/chat/completions")
        payload = json.loads(req.data.decode("utf-8"))
        self.assertEqual(payload["model"], "test-model")
        self.assertEqual(payload["messages"], [{"role": "user", "content": "review prompt"}])
        self.assertTrue(payload["stream"])
        self.assertEqual(req.get_header("Authorization"), "Bearer test-key")
        self.assertEqual("".join(received), "Reviewer: agent\nSHA256: " + "0" * 64)

    def test_dedicated_review_agent_file_denies_all_tools(self):
        agent_file = (
            Path(review_dirty_data.REPO) / ".opencode" / "agents"
            / "dirty-data-review.md"
        )
        content = agent_file.read_text(encoding="utf-8")
        self.assertIn("mode: primary", content)
        self.assertIn('action: "*"', content)
        self.assertIn('resource: "*"', content)
        self.assertIn("effect: deny", content)
        self.assertIn("Do not use tools", content)
        self.assertIn("Never write", content)


class MergeReviewTests(unittest.TestCase):
    def make_repo(self, dirty_text, train_text="User: old?\nJoe: oldans\n"):
        import merge_dirty_data
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        expert = base / "tree"
        expert.mkdir()
        dirty = expert / "dirty-data.txt"
        dirty.write_text(dirty_text, encoding="utf-8")
        train = expert / "tree_train.txt"
        train.write_text(train_text, encoding="utf-8")
        digest = hashlib.sha256(dirty.read_bytes()).hexdigest()
        return merge_dirty_data, base, expert, dirty, train, digest

    def write_review(self, path, reviewer, digest, verdicts):
        path.write_text(
            f"Reviewer: {reviewer}\nSHA256: {digest}\n"
            + "\n".join(verdicts) + "\n",
            encoding="utf-8",
        )

    def test_merge_read_review_is_strict_about_format_and_sha(self):
        merge, _base, expert, _dirty, _train, digest = self.make_repo(
            "User: Q1?\nJoe: A1\n"
        )
        review = expert / "dirty-data.review.txt"
        bad_texts = [
            f"Reviewer: a\nReviewer: b\nSHA256: {digest}\n0:ACCEPT\n",
            f"Reviewer: a\nSHA256: {digest}\nSHA256: {digest}\n0:ACCEPT\n",
            f"Reviewer: a\nSHA256: {digest.upper()}\n0:ACCEPT\n",
            f"Reviewer: a\nSHA256: {digest}\n0:ACCEPT\nextra prose\n",
            f"Reviewer: a\nSHA256: {digest}\n",
            f"Reviewer: a\nSHA256: {digest}\n0:ACCEPT\n0:REJECT:dup\n",
            f"Reviewer: a\nSHA256: {digest}\n1:ACCEPT\n0:ACCEPT\n",
            f"Reviewer: a\nSHA256: {digest}\n0:ACCEPT\n1:ACCEPT\n",
            f"SHA256: {digest}\nReviewer: a\n0:ACCEPT\n",
            f"Reviewer: \nSHA256: {digest}\n0:ACCEPT\n",
            "",
        ]
        for text in bad_texts:
            with self.subTest(text=text):
                review.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    merge.read_review(str(review), digest, 1)
        self.write_review(review, "a", digest, ["0:REJECT: reason"])
        reviewer, verdicts = merge.read_review(str(review), digest, 1)
        self.assertEqual(reviewer, "a")
        self.assertEqual(verdicts, {0: "REJECT"})

    def test_merge_refuses_stale_or_malformed_review_without_writing(self):
        for label, review_text in (
            ("stale-sha", "Reviewer: a\nSHA256: " + "0" * 64 + "\n0:ACCEPT\n"),
            ("extra-line", "Reviewer: a\nSHA256: {digest}\n0:ACCEPT\njunk\n"),
        ):
            with self.subTest(label=label):
                merge, base, expert, _dirty, train, digest = self.make_repo(
                    "User: Q1?\nJoe: A1\n"
                )
                review = expert / "dirty-data.review.txt"
                review.write_text(
                    review_text.format(digest=digest), encoding="utf-8"
                )
                before = train.read_text(encoding="utf-8")
                with patch.object(merge, "BASE", str(base)):
                    merge.merge("tree")
                self.assertEqual(train.read_text(encoding="utf-8"), before)
                self.assertFalse((expert / "merge_dirty_data.log").exists())

    def test_merge_v2_requires_case_insensitive_independent_reviewer(self):
        merge, base, expert, _dirty, train, digest = self.make_repo(
            "User: Q1?\nJoe: A1\n"
        )
        self.write_review(
            expert / "dirty-data.review.txt", "Agent-One", digest, ["0:ACCEPT"]
        )
        self.write_review(
            expert / "dirty-data.review_v2.txt", " agent-one ", digest, ["0:ACCEPT"]
        )
        before = train.read_text(encoding="utf-8")
        with patch.object(merge, "BASE", str(base)):
            merge.merge("tree", require_v2=True)
        self.assertEqual(train.read_text(encoding="utf-8"), before)
        self.write_review(
            expert / "dirty-data.review_v2.txt", "agent-two", digest, ["0:REJECT:bad"]
        )
        with patch.object(merge, "BASE", str(base)):
            merge.merge("tree", require_v2=True)
        self.assertEqual(train.read_text(encoding="utf-8"), before)

    def test_merge_context_block_uses_train_question_for_dedup_and_preserves_lines(self):
        dirty_text = (
            "prev:\nUser: old?\nJoe: oldans\ntrain:\n"
            "User: new question?\nJoe: new answer\n"
        )
        merge, base, expert, _dirty, train, digest = self.make_repo(dirty_text)
        self.write_review(
            expert / "dirty-data.review.txt", "agent", digest, ["0:ACCEPT"]
        )
        with patch.object(merge, "BASE", str(base)):
            merge.merge("tree")
        self.assertEqual(
            train.read_text(encoding="utf-8"),
            "User: old?\nJoe: oldans\n"
            "prev:\nUser: old?\nJoe: oldans\ntrain:\n"
            "User: new question?\nJoe: new answer\n\n",
        )
        self.assertEqual(
            merge.primary_question(dirty_text.strip().splitlines()),
            "new question?",
        )

    def test_merge_accepts_only_both_accepted_blocks_and_preserves_format(self):
        dirty_text = (
            "User: keep?\nJoe: yes\n\n"
            "User: reject?\nJoe: no\n\n"
            "User: second-review-reject?\nJoe: no\n"
        )
        merge, base, expert, _dirty, train, digest = self.make_repo(
            dirty_text, train_text=""
        )
        self.write_review(
            expert / "dirty-data.review.txt", "agent-one", digest,
            ["0:ACCEPT", "1:ACCEPT", "2:ACCEPT"],
        )
        self.write_review(
            expert / "dirty-data.review_v2.txt", "agent-two", digest,
            ["0:ACCEPT", "1:REJECT:bad", "2:ACCEPT"],
        )
        with patch.object(merge, "BASE", str(base)):
            merge.merge("tree", require_v2=True)
        self.assertEqual(
            train.read_text(encoding="utf-8"),
            "User: keep?\nJoe: yes\n\n"
            "User: second-review-reject?\nJoe: no\n\n",
        )
        self.assertTrue((expert / "merge_dirty_data.log").exists())


class SelectionAndCliTests(unittest.TestCase):
    def make_repo(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        experts = root / "data" / "experts"
        briefs = experts / "tree" / "training_briefs"
        briefs.mkdir(parents=True)
        brief = briefs / "b.md"
        brief.write_text("brief", encoding="utf-8")
        (root / "data" / "experts.json").write_text(
            json.dumps({"experts": [{"name": "tree", "enabled": True}]}),
            encoding="utf-8",
        )
        outside = root / "outside.md"
        outside.write_text("brief", encoding="utf-8")
        return root, experts, brief, outside

    def test_discover_targets_and_review_targets_reject_traversal_and_outside_brief(self):
        root, experts, brief, outside = self.make_repo()
        with patch.object(review_dirty_data, "REPO", root), \
                patch.object(review_dirty_data, "EXPERTS_DIR", experts):
            args = SimpleNamespace(expert=["../tree"], all_briefs=True, brief=[])
            with self.assertRaises(ValueError):
                discover_targets(args)
            args = SimpleNamespace(expert=["tree"], all_briefs=False,
                                   brief=[str(outside)])
            with self.assertRaises(ValueError):
                discover_targets(args)
            args = SimpleNamespace(expert=["tree"], all_briefs=True, brief=[])
            self.assertEqual(discover_targets(args), [("tree", brief.resolve())])
            args = SimpleNamespace(expert=["tree"], all_briefs=False, brief=[])
            self.assertEqual(
                discover_review_targets(args),
                [("tree", (brief.resolve(),))],
            )

    def test_cli_parser_supports_require_v2_and_selection_flags(self):
        args = build_parser().parse_args([
            "--expert", "tree",
            "--brief", "data/experts/tree/training_briefs/b.md",
            "--require-v2",
            "--dry-run",
        ])
        self.assertTrue(args.require_v2)
        self.assertTrue(args.dry_run)
        self.assertEqual(args.expert, ["tree"])
        self.assertEqual(len(args.brief), 1)

    def test_dry_run_main_reports_status_without_writing_review_or_train(self):
        root, experts, brief, outside = self.make_repo()
        tree = experts / "tree"
        dirty = tree / "dirty-data.txt"
        dirty.write_text("User: Q?\nJoe: A\n", encoding="utf-8")
        train = tree / "tree_train.txt"
        train.write_text("User: old?\nJoe: oldans\n", encoding="utf-8")
        digest = hashlib.sha256(dirty.read_bytes()).hexdigest()
        output = io.StringIO()
        with patch.object(review_dirty_data, "REPO", root), \
                patch.object(review_dirty_data, "EXPERTS_DIR", experts), \
                patch.object(review_dirty_data, "load_local_env"), \
                patch.object(review_dirty_data.sys, "argv",
                             ["review_dirty_data.py", "--expert", "tree", "--dry-run"]), \
                patch.object(review_dirty_data.sys, "stdout", output):
            code = review_dirty_data.main()
        self.assertEqual(code, 0)
        self.assertIn("Dry run", output.getvalue())
        self.assertIn(digest, output.getvalue())
        self.assertFalse((tree / "dirty-data.review.txt").exists())
        self.assertEqual(
            train.read_text(encoding="utf-8"),
            "User: old?\nJoe: oldans\n",
        )

    def test_status_output_is_compact_and_readable(self):
        output = io.StringIO()
        with patch.object(review_dirty_data.sys, "stdout", output):
            review_dirty_data.print_status(
                "review_complete",
                "tree | primary review | accept=1 reject=0",
            )
        line = output.getvalue().strip()
        self.assertRegex(line, r"^\d{2}:\d{2}  ✅ Reviewed \| ")
        self.assertNotRegex(line, r"\d{4}-\d{2}-\d{2}T")


if __name__ == "__main__":
    unittest.main()
