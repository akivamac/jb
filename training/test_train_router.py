import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import train_router


def fake_augment(msg, expert):
    return [f"{msg} variant {i}" for i in range(3)]


def identity_augment(msg, expert):
    return [msg]


def exploding_augment(msg, expert):
    if msg.startswith("new"):
        return [f"{msg} variant {i}" for i in range(500)]
    return [f"{msg} variant {i}" for i in range(2)]


class DummyTokenizer:
    def encode(self, text):
        return [1, 2]


class SelectExamplesTests(unittest.TestCase):
    def test_recent_tail_is_included_preferentially(self):
        older = [f"old message {i}" for i in range(20)]
        recent = ["new message one", "new message two"]
        rng = np.random.RandomState(7)
        selected = train_router.select_examples_for_class(
            older + recent, "knowledge", 2, rng,
            target_per_class=20, augment_fn=fake_augment)
        expected_recent = {
            f"{msg} variant {i}" for msg in recent for i in range(3)
        }
        self.assertEqual(len(selected), 20)
        self.assertTrue(expected_recent.issubset(set(selected)))
        self.assertEqual(len(selected), len(set(selected)))

    def test_deterministic_with_seed(self):
        raw = [f"message {i}" for i in range(30)]
        selected_a = train_router.select_examples_for_class(
            raw, "knowledge", 5, np.random.RandomState(13),
            target_per_class=25, augment_fn=fake_augment)
        selected_b = train_router.select_examples_for_class(
            raw, "knowledge", 5, np.random.RandomState(13),
            target_per_class=25, augment_fn=fake_augment)
        self.assertEqual(selected_a, selected_b)

    def test_exploding_recent_message_is_capped_and_old_data_kept(self):
        older = [f"old message {i}" for i in range(40)]
        raw = older + ["new message"]
        selected = train_router.select_examples_for_class(
            raw, "knowledge", 1, np.random.RandomState(3),
            target_per_class=40, augment_fn=exploding_augment)
        max_base_share = max(1, int(40 * train_router.MAX_RECENT_SOURCE_SHARE))
        recent_selected = [m for m in selected if m.startswith("new message")]
        old_selected = [m for m in selected if m.startswith("old message")]
        self.assertEqual(len(selected), 40)
        self.assertEqual(len(selected), len(set(selected)))
        self.assertLessEqual(len(recent_selected), max_base_share)
        self.assertGreater(len(old_selected), 0)

    def test_recent_blocks_zero_falls_back_without_recent_bias(self):
        raw = [f"message {i}" for i in range(20)]
        target = 1
        for seed in range(10):
            selected = train_router.select_examples_for_class(
                raw, "knowledge", 1, np.random.RandomState(seed),
                target_per_class=target, augment_fn=identity_augment)
            self.assertEqual(selected, [raw[-1]])
        includes_last = 0
        for seed in range(40):
            selected = train_router.select_examples_for_class(
                raw, "knowledge", 0, np.random.RandomState(seed),
                target_per_class=target, augment_fn=identity_augment)
            self.assertEqual(len(selected), 1)
            includes_last += selected[0] == raw[-1]
        self.assertGreater(includes_last, 0)
        self.assertLess(includes_last, 40)

    def test_tiny_new_only_corpora_are_handled(self):
        selected = train_router.select_examples_for_class(
            ["only recent message"], "knowledge", 5,
            np.random.RandomState(1), target_per_class=300,
            augment_fn=fake_augment)
        self.assertEqual(len(selected), 3)
        self.assertEqual(len(selected), len(set(selected)))

        capped = train_router.select_examples_for_class(
            ["new only exploding"], "knowledge", 1,
            np.random.RandomState(1), target_per_class=40,
            augment_fn=exploding_augment)
        max_base_share = max(1, int(40 * train_router.MAX_RECENT_SOURCE_SHARE))
        self.assertGreater(len(capped), 0)
        self.assertLessEqual(len(capped), max_base_share)
        self.assertEqual(len(capped), len(set(capped)))

    def test_empty_corpus_returns_no_examples(self):
        self.assertEqual(
            train_router.select_examples_for_class(
                [], "knowledge", 5, np.random.RandomState(1),
                augment_fn=fake_augment),
            [],
        )

    def test_duplicate_candidates_across_old_and_recent_are_emitted_once(self):
        def overlapping_augment(msg, expert):
            if msg == "old":
                return ["shared", "old only"]
            if msg == "new":
                return ["shared", "new only"]
            return []

        selected = train_router.select_examples_for_class(
            ["old", "new"], "knowledge", 1,
            np.random.RandomState(1), target_per_class=10,
            augment_fn=overlapping_augment)
        self.assertEqual(
            sorted(selected), ["new only", "old only", "shared"])
        self.assertEqual(len(selected), len(set(selected)))


class RouterDatasetTests(unittest.TestCase):
    def test_load_expert_messages_preserves_file_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            expert_dir = os.path.join(tmp, "knowledge")
            os.makedirs(expert_dir)
            with open(os.path.join(expert_dir, "knowledge_train.txt"), "w") as f:
                f.write(
                    "User: First question\nJoe: First answer\n\n"
                    "User: Second question\nJoe: Second answer\n\n"
                    "User: Third question\nJoe: Third answer\n"
                )
            with mock.patch.object(train_router, "EXPERT_DIR", tmp):
                messages = train_router.load_expert_messages("knowledge")
        self.assertEqual(
            messages,
            ["first question", "second question", "third question"],
        )

    def test_build_dataset_is_seeded_balanced_and_keeps_every_expert(self):
        def synthetic_loader(expert):
            return [f"{expert} question {i}" for i in range(120)]

        with mock.patch.object(train_router, "load_expert_messages", synthetic_loader), \
                mock.patch.object(train_router, "augment", fake_augment), \
                contextlib.redirect_stdout(io.StringIO()):
            X_a, Y_a = train_router.build_dataset(
                DummyTokenizer(), recent_blocks=10, seed=42)
            X_b, Y_b = train_router.build_dataset(
                DummyTokenizer(), recent_blocks=10, seed=42)

        np.testing.assert_array_equal(X_a, X_b)
        np.testing.assert_array_equal(Y_a, Y_b)
        self.assertEqual(Y_a.shape[1], len(train_router.EXPERTS))
        self.assertEqual(Y_a.shape[0], 300 * len(train_router.EXPERTS))
        np.testing.assert_array_equal(
            Y_a.sum(axis=0),
            np.full(len(train_router.EXPERTS), 300),
        )


class CliTests(unittest.TestCase):
    def test_recent_blocks_cli_defaults_and_disable(self):
        defaults = train_router.parse_args([])
        self.assertEqual(
            defaults.recent_blocks, train_router.DEFAULT_RECENT_BLOCKS)
        self.assertGreater(defaults.recent_blocks, 0)
        disabled = train_router.parse_args(["--recent-blocks", "0"])
        self.assertEqual(disabled.recent_blocks, 0)
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                train_router.parse_args(["--recent-blocks", "-1"])


if __name__ == "__main__":
    unittest.main()
