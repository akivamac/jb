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


class TextTokenizer:
    """Encode each distinct text as one unique token so tests can trace rows."""
    def __init__(self):
        self.vocab = {}
        self.id_to_text = {}

    def encode(self, text):
        if text not in self.vocab:
            token_id = len(self.vocab) + 1
            self.vocab[text] = token_id
            self.id_to_text[token_id] = text
        return [self.vocab[text]]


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
        counts = {m: 0 for m in raw}
        n_seeds = 400
        for seed in range(n_seeds):
            selected = train_router.select_examples_for_class(
                raw, "knowledge", 0, np.random.RandomState(seed),
                target_per_class=target, augment_fn=identity_augment)
            self.assertEqual(len(selected), 1)
            counts[selected[0]] += 1
        # Random across the whole file, not biased toward the tail.
        self.assertGreater(len([c for c in counts.values() if c > 0]), 12)
        self.assertGreater(counts[raw[0]], 0)
        self.assertGreater(counts[raw[len(raw) // 2]], 0)
        self.assertLess(abs(counts[raw[-1]] - counts[raw[0]]), n_seeds * 0.2)
        self.assertLess(max(counts.values()), n_seeds * 0.25)

    def test_uniform_sampling_over_unique_augmentations_dedupes_sources(self):
        raw = ["only message"] * 5 + [f"message {i}" for i in range(5)]
        counts = {}
        for seed in range(200):
            selected = train_router.select_examples_for_class(
                raw, "knowledge", 0, np.random.RandomState(seed),
                target_per_class=1, augment_fn=identity_augment)
            counts[selected[0]] = counts.get(selected[0], 0) + 1
        self.assertEqual(set(counts), {"only message"} | {f"message {i}" for i in range(5)})
        self.assertLess(max(counts.values()), 90)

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
                DummyTokenizer(), recent_blocks=10, mixed_samples=0, seed=42,
                target_per_class=300, augment_share=0.25)
            X_b, Y_b = train_router.build_dataset(
                DummyTokenizer(), recent_blocks=10, mixed_samples=0, seed=42,
                target_per_class=300, augment_share=0.25)

        np.testing.assert_array_equal(X_a, X_b)
        np.testing.assert_array_equal(Y_a, Y_b)
        self.assertEqual(Y_a.shape[1], len(train_router.EXPERTS))
        self.assertEqual(Y_a.shape[0], 300 * len(train_router.EXPERTS))
        np.testing.assert_array_equal(
            Y_a.sum(axis=0),
            np.full(len(train_router.EXPERTS), 300),
        )

    def test_build_dataset_default_is_random_not_tail_biased(self):
        def synthetic_loader(expert):
            return [f"{expert} question {i}" for i in range(120)]

        with mock.patch.object(train_router, "load_expert_messages", synthetic_loader), \
                mock.patch.object(train_router, "augment", fake_augment), \
                contextlib.redirect_stdout(io.StringIO()):
            X_a, Y_a = train_router.build_dataset(
                DummyTokenizer(), seed=42, mixed_samples=0,
                target_per_class=100, augment_share=0.0)
            X_b, Y_b = train_router.build_dataset(
                DummyTokenizer(), seed=42, mixed_samples=0,
                target_per_class=100, augment_share=0.0)
            self.assertEqual(train_router.DEFAULT_RECENT_BLOCKS, 0)
        np.testing.assert_array_equal(X_a, X_b)
        np.testing.assert_array_equal(Y_a, Y_b)
        self.assertEqual(Y_a.shape[0], 100 * len(train_router.EXPERTS))

    def test_build_dataset_contains_targeted_generic_mixed_prompts(self):
        def synthetic_loader(expert):
            return [f"{expert} question {i}" for i in range(120)]

        tok = TextTokenizer()
        with mock.patch.object(train_router, "load_expert_messages", synthetic_loader), \
                mock.patch.object(train_router, "augment", fake_augment), \
                contextlib.redirect_stdout(io.StringIO()):
            X, Y = train_router.build_dataset(
                tok, mixed_samples=20, seed=42,
                target_per_class=300, augment_share=0.25)
        texts = {tok.id_to_text[int(row[0])] for row in X}
        for prompt in ("hi, what is something?",
                       "hey, what are scales?",
                       "good morning, how do fish breathe?",
                       "hello! what is that?",
                       "hey joe, what is it?"):
            self.assertIn(prompt, texts)

    def test_build_dataset_adds_mixed_intent_rows_with_soft_labels(self):
        greeting_idx = train_router.EXPERTS.index("greeting")

        def synthetic_loader(expert):
            return [f"{expert} question {i}" for i in range(120)]

        with mock.patch.object(train_router, "load_expert_messages", synthetic_loader), \
                mock.patch.object(train_router, "augment", fake_augment), \
                contextlib.redirect_stdout(io.StringIO()):
            X_a, Y_a = train_router.build_dataset(
                DummyTokenizer(), mixed_samples=20, seed=42,
                target_per_class=300, augment_share=0.25)
            X_b, Y_b = train_router.build_dataset(
                DummyTokenizer(), mixed_samples=20, seed=42,
                target_per_class=300, augment_share=0.25)
            X_none, Y_none = train_router.build_dataset(
                DummyTokenizer(), mixed_samples=0, seed=42,
                target_per_class=300, augment_share=0.25)

        np.testing.assert_array_equal(X_a, X_b)
        np.testing.assert_array_equal(Y_a, Y_b)
        targeted = train_router.build_targeted_mixed_examples()
        expected_mixed = 20 * (len(train_router.EXPERTS) - 1) + len(targeted)
        self.assertEqual(Y_a.shape[0], 300 * len(train_router.EXPERTS))
        self.assertEqual(Y_none.shape[0], 300 * len(train_router.EXPERTS))
        mixed_rows = (Y_a > 0).sum(axis=1) == 2
        self.assertEqual(int(mixed_rows.sum()), expected_mixed)
        mixed_labels = Y_a[mixed_rows]
        for row in mixed_labels:
            self.assertAlmostEqual(float(row.sum()), 1.0, places=6)
            active = np.where(row > 0)[0]
            self.assertEqual(len(active), 2)
            self.assertIn(greeting_idx, active)
            self.assertAlmostEqual(float(row[greeting_idx]), 0.5, places=6)
            self.assertEqual([round(float(v), 6) for v in row[active]], [0.5, 0.5])
        # Every expert's single-label rows are still represented, and total
        # label mass stays balanced across classes despite mixed rows.
        single_rows = Y_a[(Y_a > 0).sum(axis=1) == 1]
        expected_single = (
            np.full(len(train_router.EXPERTS), 300.0)
            - mixed_labels.sum(axis=0)
        )
        self.assertEqual(single_rows.shape[0], int(round(float(expected_single.sum()))))
        np.testing.assert_allclose(single_rows.sum(axis=0), expected_single, atol=1e-4)
        np.testing.assert_allclose(
            Y_a.sum(axis=0),
            np.full(len(train_router.EXPERTS), 300.0),
            atol=1e-4,
        )
        # Because DummyTokenizer maps every prompt to the same ids, mixed and
        # single rows are distinguished by their labels; X still encoded.
        self.assertEqual(X_a.shape[0], Y_a.shape[0])
        self.assertEqual(X_none.shape[0], Y_none.shape[0])
        self.assertEqual(X_a.shape[1], train_router.SEQ_LEN)


class MixedExamplesTests(unittest.TestCase):
    def test_build_mixed_examples_uses_real_messages_and_is_deterministic(self):
        raw_by_expert = {
            expert: [f"{expert} raw question {i}" for i in range(10)]
            for expert in train_router.EXPERTS
        }
        a = train_router.build_mixed_examples(
            raw_by_expert, 5, np.random.RandomState(11))
        b = train_router.build_mixed_examples(
            raw_by_expert, 5, np.random.RandomState(11))
        self.assertEqual(a, b)
        self.assertEqual(len(a), 5 * (len(train_router.EXPERTS) - 1))
        self.assertEqual(len(a), len(set(prompt for prompt, _ in a)))
        for prompt, other_idx in a:
            self.assertNotEqual(other_idx, train_router.EXPERTS.index("greeting"))
            self.assertTrue(
                any(prompt.startswith(prefix)
                    for prefix in train_router.GREETING_PREFIXES))
            expert = train_router.EXPERTS[other_idx]
            self.assertTrue(
                any(prompt == f"{prefix}{msg}".strip()
                    for prefix in train_router.GREETING_PREFIXES
                    for msg in raw_by_expert[expert]))
        # Every non-greeting expert receives samples.
        self.assertEqual(
            {other_idx for _, other_idx in a},
            set(range(len(train_router.EXPERTS))) - {train_router.EXPERTS.index("greeting")},
        )

    def test_build_mixed_examples_disabled_and_skips_greeting(self):
        raw_by_expert = {
            expert: [f"{expert} raw question"]
            for expert in train_router.EXPERTS
        }
        self.assertEqual(
            train_router.build_mixed_examples(
                raw_by_expert, 0, np.random.RandomState(1)),
            [],
        )
        mixed = train_router.build_mixed_examples(
            raw_by_expert, 4, np.random.RandomState(1))
        self.assertFalse(any(
            train_router.EXPERTS[other_idx] == "greeting"
            for _, other_idx in mixed))
        # Deduplicated candidate prompts, one per prefix per expert message.
        self.assertEqual(
            len(mixed),
            min(4, len(train_router.GREETING_PREFIXES))
            * (len(train_router.EXPERTS) - 1),
        )

    def test_targeted_mixed_probes_cover_generic_content_questions(self):
        probes = train_router.build_targeted_mixed_examples()
        self.assertEqual(len(probes), len(set(p for p, _ in probes)))
        prompts = {p for p, _ in probes}
        self.assertIn("hi, what is something?", prompts)
        self.assertIn("hi, what is something", prompts)
        self.assertIn("hey, what is that?", prompts)
        self.assertIn("hey, what is this?", prompts)
        self.assertIn("hey, what is it?", prompts)
        self.assertIn("hey, what are scales?", prompts)
        self.assertIn("hey joe, what is a fish?", prompts)
        self.assertIn("good morning, how do fish breathe?", prompts)
        self.assertIn("good evening, what is 2+2?", prompts)
        self.assertTrue(all(
            train_router.EXPERTS[idx] != "greeting" for _, idx in probes))
        knowledge_idx = train_router.EXPERTS.index("knowledge")
        self.assertGreater(
            sum(1 for p, idx in probes
                if idx == knowledge_idx and "something" in p),
            0,
        )
        # Generic knowledge fallbacks are part of knowledge augmentation and
        # augment() still returns raw messages unchanged.
        knowledge_augs = set(
            train_router.class_keyword_augmentations("knowledge"))
        for fallback in ("what is something", "what is something?",
                         "what is that?", "what is this?", "what is it?",
                         "what's that?"):
            self.assertIn(fallback, knowledge_augs)
        self.assertIn("raw prompt",
                      train_router.augment("raw prompt", "knowledge"))


class RawFirstDatasetTests(unittest.TestCase):
    def test_split_raw_messages_resolves_conflicts_and_holds_out_raw(self):
        raw = {e: [] for e in train_router.EXPERTS}
        raw["greeting"] = ["i am bored", "hello there", "hi"]
        raw["emotion"] = ["i am bored", "i am sad", "i am happy"]
        raw["knowledge"] = ["what is x", "shared question"]
        raw["fish"] = ["shared question", "what is a fish", "what are scales"]
        train_a, val_a = train_router.split_raw_messages(raw, seed=7, val_frac=0.34)
        train_b, val_b = train_router.split_raw_messages(raw, seed=7, val_frac=0.34)
        self.assertEqual(train_a, train_b)
        self.assertEqual(val_a, val_b)
        for expert in train_router.EXPERTS:
            all_msgs = set(train_a[expert]) | set(val_a[expert])
            self.assertEqual(set(train_a[expert]) & set(val_a[expert]), set())
            self.assertEqual(len(train_a[expert] + val_a[expert]), len(all_msgs))
        # Later experts win exact cross-class conflicts.
        self.assertNotIn("i am bored", train_a["greeting"] + val_a["greeting"])
        self.assertIn("i am bored", train_a["emotion"] + val_a["emotion"])
        self.assertNotIn("shared question", train_a["knowledge"] + val_a["knowledge"])
        self.assertIn("shared question", train_a["fish"] + val_a["fish"])

    def test_class_keyword_augmentations_are_specific_and_collision_free(self):
        pools = {}
        for expert in train_router.EXPERTS:
            augs = train_router.augment(f"{expert} raw prompt", expert)
            self.assertIn(f"{expert} raw prompt", augs)
            pools[expert] = set(train_router.class_keyword_augmentations(expert))
        all_strings = [m for pool in pools.values() for m in pool]
        self.assertEqual(len(all_strings), len(set(all_strings)))
        self.assertNotIn("what is a commit", pools["coding"])
        self.assertIn("how do i use api", pools["coding"])
        self.assertTrue(any("in python" in m for m in pools["python"]))

    def test_build_dataset_drops_cross_class_raw_and_aug_conflicts(self):
        raw = {
            expert: [f"{expert} raw {i}" for i in range(6)]
            for expert in train_router.EXPERTS
        }
        raw["knowledge"].append("dup raw")
        raw["coding"].append("dup raw")

        def overlapping_augment(msg, expert):
            return ["shared aug", msg]

        tokenizer = TextTokenizer()
        with mock.patch.object(train_router, "augment", overlapping_augment), \
                contextlib.redirect_stdout(io.StringIO()):
            X, Y = train_router.build_dataset(
                tokenizer, seed=1, mixed_samples=0, target_per_class=20,
                raw_by_expert=raw, augment_share=0.25)
        self.assertEqual(X.shape[0], Y.shape[0])
        labels_by_text = {}
        for row, label in zip(X, Y):
            text = tokenizer.id_to_text[int(row[0])]
            cls = int(np.argmax(label))
            self.assertNotIn(text, labels_by_text,
                             msg=f"duplicate cross-class training string: {text}")
            labels_by_text[text] = cls
        self.assertNotIn("shared aug", labels_by_text)
        self.assertIn("dup raw", labels_by_text)
        self.assertEqual(labels_by_text["dup raw"], train_router.EXPERTS.index("coding"))

    def test_build_dataset_excludes_heldout_messages_and_augmentations(self):
        raw = {
            expert: [f"{expert} raw {i}" for i in range(4)]
            for expert in train_router.EXPERTS
        }

        def leaked_augment(msg, expert):
            return [msg, "what is gravity"]

        tokenizer = TextTokenizer()
        with mock.patch.object(train_router, "augment", leaked_augment), \
                contextlib.redirect_stdout(io.StringIO()):
            X, Y = train_router.build_dataset(
                tokenizer, seed=3, mixed_samples=0, target_per_class=8,
                raw_by_expert=raw, augment_share=0.25,
                exclude_messages={"what is gravity"})
        texts = {tokenizer.id_to_text[int(row[0])] for row in X}
        self.assertNotIn("what is gravity", texts)
        self.assertEqual(X.shape[0], Y.shape[0])


class RouteSimulationTests(unittest.TestCase):
    def test_route_message_thresholds_match_server(self):
        import eval_router

        class FakeModel:
            def __init__(self, probs):
                self.probs = np.array(probs, dtype=np.float32)

            def predict(self, ids):
                return self.probs

        class Tok:
            def encode(self, text):
                return [1, 2]

        n = len(train_router.EXPERTS)
        high = np.zeros(n, dtype=np.float32)
        high[train_router.EXPERTS.index("fish")] = 0.9
        high[train_router.EXPERTS.index("greeting")] = 0.1
        selected, _ = eval_router.route_message_like_server(
            FakeModel(high), Tok(), "whatever")
        self.assertEqual([name for name, _ in selected], ["fish"])

        mixed = np.zeros(n, dtype=np.float32)
        g = train_router.EXPERTS.index("greeting")
        f = train_router.EXPERTS.index("fish")
        mixed[g] = 0.5
        mixed[f] = 0.4
        selected, _ = eval_router.route_message_like_server(
            FakeModel(mixed), Tok(), "hey, what is a fish?")
        self.assertEqual({name for name, _ in selected}, {"greeting", "fish"})
        self.assertAlmostEqual(sum(w for _, w in selected), 1.0, places=5)
        # Squared weights: 0.5^2 / (0.5^2 + 0.4^2)
        weights = dict(selected)
        self.assertAlmostEqual(weights["greeting"], 25 / 41, places=4)
        self.assertAlmostEqual(weights["fish"], 16 / 41, places=4)


class RoutingFallbackTests(unittest.TestCase):
    class EchoTokenizer:
        def encode(self, text):
            return [text] if text else []

    class TableModel:
        def __init__(self, table, n):
            self.table = table
            self.n = n

        def predict(self, ids):
            return np.array(self.table[ids[0]], dtype=np.float32)

    def _probs(self, **weights):
        out = np.zeros(len(train_router.EXPERTS), dtype=np.float32)
        for name, value in weights.items():
            out[train_router.EXPERTS.index(name)] = value
        return out

    def test_split_greeting_prefix_and_pure_pleasantries(self):
        import routing
        cases = {
            "hi, what is something?": ("hi,", "what is something?"),
            "Hey, how do i use git?": ("Hey,", "how do i use git?"),
            "hey joe, what is gravity?": ("hey joe,", "what is gravity?"),
            "good morning, what is a horse?": (
                "good morning,", "what is a horse?"),
            "hello! how do fish breathe?": (
                "hello!", "how do fish breathe?"),
            "hi there": ("hi there", ""),
            "hi": ("hi", ""),
            "what is something?": (None, "what is something?"),
        }
        for message, expected in cases.items():
            self.assertEqual(routing.split_greeting_prefix(message), expected)
        for pleasantry in ("how are you?", "how's it going?", "what's up?",
                           "there", "thanks!", "joe"):
            self.assertTrue(routing.is_pure_greeting_remainder(pleasantry))
        self.assertFalse(routing.is_pure_greeting_remainder("what is gravity?"))

    def test_punctuation_only_falls_back_to_knowledge(self):
        import routing
        n = len(train_router.EXPERTS)
        calls = []

        class NoCallModel:
            def predict(self, ids):
                calls.append(ids)
                return np.ones(n) / n

        for message in ("...", "???", "?!", "—"):
            selected, top, info = routing.route_message_details(
                NoCallModel(), self.EchoTokenizer(), message)
            self.assertEqual(selected, [("knowledge", 1.0)])
            self.assertEqual(top, {"knowledge": 1.0})
            self.assertEqual(info["fallback"], "punctuation")
        self.assertEqual(calls, [])
        # If knowledge is unavailable, fall back to cot.
        selected, _, _ = routing.route_message_details(
            NoCallModel(), self.EchoTokenizer(), "...",
            available={"cot": object()})
        self.assertEqual(selected, [("cot", 1.0)])

    def test_greeting_prefix_blends_with_remainder_expert(self):
        import routing
        model = self.TableModel({
            "hi, what is gravity?": self._probs(greeting=0.96, tree=0.02),
            "what is gravity?": self._probs(knowledge=0.82, horse=0.1),
        }, len(train_router.EXPERTS))
        selected, top, info = routing.route_message_details(
            model, self.EchoTokenizer(), "hi, what is gravity?")
        weights = dict(selected)
        self.assertEqual(set(weights), {"greeting", "knowledge"})
        self.assertAlmostEqual(weights["greeting"], 0.5, places=5)
        self.assertAlmostEqual(weights["knowledge"], 0.5, places=5)
        self.assertAlmostEqual(top["greeting"], 0.5, places=5)
        self.assertAlmostEqual(top["knowledge"], 0.5, places=5)
        self.assertEqual(info["fallback"], "greeting_prefix")
        self.assertEqual(info["remainder"], "what is gravity?")

    def test_greeting_only_remainder_does_not_blend(self):
        import routing
        model = self.TableModel({
            "hi, how are you?": self._probs(greeting=0.95, emotion=0.02),
            "how are you?": self._probs(greeting=0.99),
        }, len(train_router.EXPERTS))
        selected, _, info = routing.route_message_details(
            model, self.EchoTokenizer(), "hi, how are you?")
        self.assertEqual([n for n, _ in selected], ["greeting"])
        self.assertIsNone(info["fallback"])

    def test_greeting_prefix_blends_even_when_raw_top_is_content(self):
        import routing
        model = self.TableModel({
            "hey, how do fish breathe?": self._probs(
                fish=0.86, greeting=0.08, reptiles=0.03),
            "how do fish breathe?": self._probs(fish=0.97, greeting=0.01),
        }, len(train_router.EXPERTS))
        selected, _, info = routing.route_message_details(
            model, self.EchoTokenizer(), "hey, how do fish breathe?")
        weights = dict(selected)
        self.assertEqual(set(weights), {"greeting", "fish"})
        self.assertAlmostEqual(weights["greeting"], 0.5, places=5)
        self.assertAlmostEqual(weights["fish"], 0.5, places=5)
        self.assertEqual(info["fallback"], "greeting_prefix")

    def test_generic_content_question_routes_to_knowledge(self):
        import routing
        n = len(train_router.EXPERTS)

        class RaisingModel:
            def predict(self, ids):
                raise AssertionError("generic question should not need the model")

        for message in ("what is something?", "what is that?",
                        "what is this?", "what is it?", "what's that?",
                        "what are those?"):
            selected, top, info = routing.route_message_details(
                RaisingModel(), self.EchoTokenizer(), message)
            self.assertEqual(selected, [("knowledge", 1.0)])
            self.assertEqual(info["fallback"], "generic_knowledge")

        # After a greeting prefix, the generic remainder likewise maps to
        # knowledge and blends with greeting rather than the raw top class.
        model = self.TableModel({
            "hi, what is that?": self._probs(greeting=0.7, cot=0.25),
        }, n)
        selected, top, info = routing.route_message_details(
            model, self.EchoTokenizer(), "hi, what is that?")
        self.assertEqual(
            {name for name, _ in selected}, {"greeting", "knowledge"})
        self.assertEqual(info["fallback"], "greeting_prefix")
        self.assertAlmostEqual(top["knowledge"], 0.5, places=5)

    def test_remainder_fallback_respects_available_experts(self):
        import routing
        model = self.TableModel({
            "hey, what is something?": self._probs(greeting=0.95),
            "what is something?": self._probs(knowledge=0.7, cot=0.2),
        }, len(train_router.EXPERTS))
        selected, _, info = routing.route_message_details(
            model, self.EchoTokenizer(), "hey, what is something?",
            available={"greeting": object(), "cot": object()})
        self.assertEqual({n for n, _ in selected}, {"greeting", "cot"})
        self.assertEqual(info["remainder_expert"], "cot")


class CliTests(unittest.TestCase):
    def test_recent_blocks_cli_defaults_and_disable(self):
        defaults = train_router.parse_args([])
        self.assertEqual(
            defaults.recent_blocks, train_router.DEFAULT_RECENT_BLOCKS)
        self.assertEqual(defaults.recent_blocks, 0)
        enabled = train_router.parse_args(["--recent-blocks", "50"])
        self.assertEqual(enabled.recent_blocks, 50)
        disabled = train_router.parse_args(["--recent-blocks", "0"])
        self.assertEqual(disabled.recent_blocks, 0)
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                train_router.parse_args(["--recent-blocks", "-1"])

    def test_mixed_samples_cli_defaults_disable_and_validation(self):
        defaults = train_router.parse_args([])
        self.assertEqual(
            defaults.mixed_samples,
            train_router.DEFAULT_MIXED_SAMPLES_PER_EXPERT,
        )
        self.assertGreater(defaults.mixed_samples, 0)
        disabled = train_router.parse_args(["--mixed-samples", "0"])
        self.assertEqual(disabled.mixed_samples, 0)
        custom = train_router.parse_args(["--mixed-samples", "7"])
        self.assertEqual(custom.mixed_samples, 7)
        defaults = train_router.parse_args([])
        self.assertEqual(defaults.steps, train_router.DEFAULT_STEPS)
        self.assertEqual(defaults.steps, 3000)
        self.assertEqual(defaults.target_per_class, train_router.TARGET_PER_CLASS)
        self.assertEqual(defaults.val_frac, train_router.RAW_VAL_FRAC)
        self.assertEqual(train_router.parse_args(["--steps", "6000"]).steps, 6000)
        self.assertEqual(train_router.parse_args(["--target-per-class", "50"]).target_per_class, 50)
        self.assertEqual(train_router.parse_args(["--val-frac", "0"]).val_frac, 0.0)
        self.assertIsNone(defaults.init_from)
        self.assertEqual(defaults.lr, 1e-3)
        self.assertEqual(defaults.weight_decay, 1e-4)
        self.assertEqual(defaults.label_smoothing, 0.0)
        self.assertEqual(train_router.parse_args(["--lr", "0.0002"]).lr, 0.0002)
        self.assertEqual(
            train_router.parse_args(["--init-from", "x.npz"]).init_from,
            "x.npz",
        )
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                train_router.parse_args(["--mixed-samples", "-1"])
            with self.assertRaises(SystemExit):
                train_router.parse_args(["--steps", "0"])
            with self.assertRaises(SystemExit):
                train_router.parse_args(["--target-per-class", "0"])
            with self.assertRaises(SystemExit):
                train_router.parse_args(["--val-frac", "1"])
            with self.assertRaises(SystemExit):
                train_router.parse_args(["--lr", "0"])
            with self.assertRaises(SystemExit):
                train_router.parse_args(["--weight-decay", "-1"])
            with self.assertRaises(SystemExit):
                train_router.parse_args(["--label-smoothing", "1"])


if __name__ == "__main__":
    unittest.main()
