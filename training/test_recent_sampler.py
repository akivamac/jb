import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from corpus import encode_training_data
from train_expert import (
    SamplerStats,
    _overlapping_flat_block_indices,
    build_conversation_groups,
    build_conversation_groups_with_meta,
    build_recent_flat_starts,
    flat_block_token_spans,
    recent_block_boundary,
    recent_flat_min_start,
    recent_group_indices,
    sample_conversation_batch,
    sample_flat_starts,
    split_blocks,
)


class CharTokenizer:
    """Deterministic one-token-per-character tokenizer for sampler tests."""

    def encode(self, text):
        return [ord(ch) for ch in text]

    def decode(self, ids):
        return ''.join(chr(int(token_id)) for token_id in ids)


class FlatRecentSamplingTests(unittest.TestCase):
    def setUp(self):
        self.tok = CharTokenizer()
        self.block_count = 300
        raw_blocks = [
            f"User: question {i}\nJoe: answer {i}"
            for i in range(self.block_count)
        ]
        self.raw = "\n\n".join(raw_blocks)
        self.blocks = split_blocks(self.raw)
        self.data, self.mask = encode_training_data(self.tok, self.raw)
        self.seq_len = 12
        self.recent_blocks = 5
        self.spans = flat_block_token_spans(self.tok, self.raw, self.blocks)
        self.min_start, boundary = recent_flat_min_start(
            self.spans, len(self.blocks), self.recent_blocks, self.seq_len
        )
        self.boundary = boundary
        self.recent_starts = build_recent_flat_starts(
            self.min_start, len(self.data), self.seq_len
        )
        self.num_starts = len(self.data) - self.seq_len

    def test_flat_block_spans_align_with_encoded_data(self):
        self.assertEqual(len(self.spans), self.block_count)
        self.assertEqual(self.boundary, self.block_count - self.recent_blocks)
        self.assertEqual(self.spans[0][0], 0)
        self.assertLessEqual(self.spans[-1][1], len(self.data))
        for index in range(1, len(self.spans)):
            self.assertLessEqual(self.spans[index - 1][1], self.spans[index][0])
        recent_start = self.spans[self.boundary][0]
        self.assertEqual(self.min_start, recent_start - self.seq_len)
        self.assertIn("User: question 299", self.tok.decode(self.data[self.spans[-1][0]:self.spans[-1][1]]))

    def test_enabled_mode_samples_recent_tail_at_configured_rate(self):
        rng = np.random.RandomState(1234)
        batch = 8
        batches = 2500  # 20,000 draws
        total = batch * batches
        recent_count = 0
        for _ in range(batches):
            starts = sample_flat_starts(
                rng, batch, self.num_starts,
                recent_starts=self.recent_starts,
                recent_prob=0.5,
            )
            self.assertTrue(np.all(starts >= 0))
            self.assertTrue(np.all(starts < self.num_starts))
            recent_count += int(np.sum(starts >= self.min_start))
        rate = recent_count / total
        tail_share = len(self.recent_starts) / self.num_starts
        expected = 0.5 + 0.5 * tail_share
        self.assertGreater(tail_share, 0.0)
        self.assertLess(tail_share, 0.05)
        self.assertGreater(rate, expected - 0.03)
        self.assertLess(rate, expected + 0.03)

    def test_full_probability_only_draws_from_recent_tail(self):
        rng = np.random.RandomState(99)
        starts = sample_flat_starts(
            rng, 200, self.num_starts,
            recent_starts=self.recent_starts,
            recent_prob=1.0,
        )
        self.assertTrue(np.all(starts >= self.min_start))
        self.assertTrue(np.all(starts < self.num_starts))

    def test_zero_prob_reproduces_uniform_sampler(self):
        rng_disabled = np.random.RandomState(2024)
        got = sample_flat_starts(
            rng_disabled, 64, self.num_starts,
            recent_starts=self.recent_starts,
            recent_prob=0.0,
        )
        rng_expected = np.random.RandomState(2024)
        expected = rng_expected.randint(0, self.num_starts, size=64)
        np.testing.assert_array_equal(got, expected)

        rng = np.random.RandomState(5)
        draws = np.concatenate([
            sample_flat_starts(
                rng, 8, self.num_starts,
                recent_starts=self.recent_starts,
                recent_prob=0.0,
            )
            for _ in range(1000)
        ])
        tail_fraction = float(np.mean(draws >= self.min_start))
        self.assertLess(tail_fraction, 0.05)

    def test_flat_context_only_uses_valid_mask_aware_starts(self):
        tok = CharTokenizer()
        legacy = [
            f"User: old {i}\nJoe: reply {i}" for i in range(20)
        ]
        contextual = [
            "prev:\nJoe: wrong answer\ntrain:\nUser: fix it\nJoe: corrected",
            "prev:\nJoe: another mistake\ntrain:\nUser: redo it\nJoe: done",
        ]
        raw = "\n\n".join(legacy + contextual)
        blocks = split_blocks(raw)
        data, target_mask = encode_training_data(tok, raw)
        self.assertFalse(np.all(target_mask))
        seq_len = 8
        valid_starts = np.asarray([
            s for s in range(0, len(data) - seq_len)
            if target_mask[s + 1:s + seq_len + 1].sum() > 0
        ], dtype=np.int64)
        spans = flat_block_token_spans(tok, raw, blocks)
        self.assertIsNotNone(spans)
        self.assertEqual(len(spans), len(blocks))
        self.assertLessEqual(spans[-1][1], len(data))
        min_start, _ = recent_flat_min_start(
            spans, len(blocks), 2, seq_len
        )
        recent_starts = build_recent_flat_starts(
            min_start, len(data), seq_len, valid_starts=valid_starts
        )
        self.assertGreater(len(recent_starts), 0)
        self.assertTrue(np.all(np.isin(recent_starts, valid_starts)))

        rng = np.random.RandomState(77)
        for probability in (0.5, 1.0):
            starts = sample_flat_starts(
                rng, 100, len(data) - seq_len,
                valid_starts=valid_starts,
                recent_starts=recent_starts,
                recent_prob=probability,
            )
            self.assertTrue(np.all(starts >= 0))
            self.assertTrue(np.all(starts < len(data) - seq_len))
            for start in starts:
                window_mask = target_mask[start + 1:start + seq_len + 1]
                self.assertGreater(float(window_mask.sum()), 0.0)
        self.assertGreaterEqual(min_start, 0)

    def test_recent_blocks_zero_disables_boundary(self):
        self.assertEqual(
            recent_block_boundary(len(self.blocks), 0), len(self.blocks)
        )
        min_start, _ = recent_flat_min_start(
            self.spans, len(self.blocks), 0, self.seq_len
        )
        self.assertIsNone(min_start)
        self.assertIsNone(build_recent_flat_starts(
            min_start, len(self.data), self.seq_len
        ))


class ConversationRecentSamplingTests(unittest.TestCase):
    def setUp(self):
        self.tok = CharTokenizer()
        self.block_count = 30
        self.blocks = [
            [f"User: question {i}", f"Joe: answer {i}"]
            for i in range(self.block_count)
        ]
        self.seq_len = 10
        self.window = 3
        self.meta = build_conversation_groups_with_meta(
            self.tok, self.blocks, self.window,
            min_tokens=self.seq_len + 1,
        )
        self.group_spans = [entry[2] for entry in self.meta]
        self.group_starts = [
            np.arange(0, len(tokens) - self.seq_len, dtype=np.int64)
            for tokens, _mask, _spans in self.meta
        ]

    def test_conversation_recency_targets_recent_groups(self):
        recent_groups = recent_group_indices(
            self.group_spans, self.block_count, 6
        )
        self.assertEqual(len(self.meta), 10)
        self.assertEqual(recent_groups, [8, 9])
        recent_set = set(recent_groups)

        rng = np.random.RandomState(314)
        batch = 8
        batches = 2500
        total = batch * batches
        recent_count = 0
        for _ in range(batches):
            gidx, starts = sample_conversation_batch(
                rng, self.group_starts, batch,
                recent_groups=recent_groups,
                recent_prob=0.7,
            )
            self.assertTrue(np.all(gidx >= 0))
            self.assertTrue(np.all(gidx < len(self.group_starts)))
            recent_count += int(sum(int(g) in recent_set for g in gidx))
            for g, start in zip(gidx, starts):
                tokens = self.meta[int(g)][0]
                self.assertGreaterEqual(start, 0)
                self.assertLess(start, len(tokens) - self.seq_len)
                self.assertLessEqual(start + self.seq_len + 1, len(tokens))
        rate = recent_count / total
        expected = 0.7 + 0.3 * (len(recent_groups) / len(self.meta))
        self.assertGreater(rate, expected - 0.025)
        self.assertLess(rate, expected + 0.025)

    def test_conversation_zero_prob_reproduces_old_uniform_draws(self):
        recent_groups = recent_group_indices(
            self.group_spans, self.block_count, 6
        )
        rng_disabled = np.random.RandomState(2718)
        got_gidx, got_starts = sample_conversation_batch(
            rng_disabled, self.group_starts, 16,
            recent_groups=recent_groups, recent_prob=0.0,
        )
        rng_expected = np.random.RandomState(2718)
        expected_gidx = rng_expected.randint(0, len(self.group_starts), size=16)
        expected_starts = [
            int(self.group_starts[g][
                rng_expected.randint(0, len(self.group_starts[g]))
            ])
            for g in expected_gidx
        ]
        np.testing.assert_array_equal(got_gidx, expected_gidx)
        self.assertEqual(got_starts, expected_starts)

        rng = np.random.RandomState(13)
        recent_gidx = []
        for _ in range(1000):
            gidx, _ = sample_conversation_batch(
                rng, self.group_starts, 8,
                recent_groups=recent_groups, recent_prob=0.0,
            )
            recent_gidx.extend(int(g) for g in gidx)
        fraction = sum(g in {8, 9} for g in recent_gidx) / len(recent_gidx)
        self.assertLess(fraction, 0.35)

    def test_conversation_full_probability_only_recent_groups(self):
        recent_groups = recent_group_indices(
            self.group_spans, self.block_count, 6
        )
        rng = np.random.RandomState(42)
        gidx, _ = sample_conversation_batch(
            rng, self.group_starts, 200,
            recent_groups=recent_groups, recent_prob=1.0,
        )
        self.assertTrue(all(int(g) in set(recent_groups) for g in gidx))


class TrailingConversationGroupTests(unittest.TestCase):
    def setUp(self):
        self.tok = CharTokenizer()

    def test_trailing_partial_group_is_merged_and_retained(self):
        blocks = [
            [f"User: q{i}", f"Joe: a{i}"] for i in range(5)
        ]
        groups = build_conversation_groups(self.tok, blocks, window=4)
        self.assertEqual(len(groups), 1)
        tokens, mask = groups[0]
        self.assertEqual(len(mask), len(tokens))
        expected_text = '\n\n'.join('\n'.join(block) for block in blocks)
        self.assertEqual(self.tok.decode(tokens), expected_text)

    def test_short_full_final_group_merges_when_min_tokens_required(self):
        long_block = lambda i: [f"User: {'x' * 40} {i}", "Joe: long answer"]
        short_block = lambda i: [f"U{i}", "J"]
        blocks = [
            long_block(0), long_block(1), short_block(2), short_block(3)
        ]
        groups_without_min = build_conversation_groups(
            self.tok, blocks, window=2
        )
        self.assertEqual(len(groups_without_min), 2)

        meta = build_conversation_groups_with_meta(
            self.tok, blocks, window=2, min_tokens=30
        )
        self.assertEqual(len(meta), 1)
        tokens, mask, block_spans = meta[0]
        self.assertGreaterEqual(len(tokens), 30)
        self.assertEqual(len(mask), len(tokens))
        self.assertEqual([span[0] for span in block_spans], [0, 1, 2, 3])
        expected_text = '\n\n'.join('\n'.join(block) for block in blocks)
        self.assertEqual(self.tok.decode(tokens), expected_text)

    def test_single_short_group_stays_available_for_flat_fallback(self):
        blocks = [[f"U{i}", "J"] for i in range(2)]
        meta = build_conversation_groups_with_meta(
            self.tok, blocks, window=4, min_tokens=100
        )
        self.assertEqual(len(meta), 1)
        self.assertLess(len(meta[0][0]), 100)


class ShortConversationGroupMergingTests(unittest.TestCase):
    def setUp(self):
        self.tok = CharTokenizer()

    @staticmethod
    def short_blocks(count):
        return [[f"U{i:02d}", "J"] for i in range(count)]

    def assert_group_coverage(self, meta, blocks):
        seen = []
        for tokens, mask, block_spans in meta:
            self.assertEqual(len(mask), len(tokens))
            previous_end = 0
            for block_index, local_start, local_end in block_spans:
                self.assertGreaterEqual(local_start, previous_end)
                self.assertGreater(local_end, local_start)
                self.assertLessEqual(local_end, len(tokens))
                block_text = '\n'.join(blocks[block_index])
                self.assertEqual(
                    self.tok.decode(tokens[local_start:local_end]),
                    block_text,
                )
                previous_end = local_end
            seen.extend(span[0] for span in block_spans)
        self.assertEqual(seen, list(range(len(blocks))))

    def test_short_window_groups_merge_to_min_tokens_without_drops(self):
        blocks = self.short_blocks(24)
        meta = build_conversation_groups_with_meta(
            self.tok, blocks, window=4, min_tokens=35
        )
        self.assertEqual(len(meta), 3)
        for tokens, _mask, block_spans in meta:
            self.assertGreaterEqual(len(tokens), 35)
            self.assertEqual(len(block_spans), 8)
        self.assert_group_coverage(meta, blocks)
        group_spans = [entry[2] for entry in meta]
        # Filtering at min_tokens (as train_expert does) keeps every group.
        retained = [entry for entry in meta if len(entry[0]) >= 35]
        self.assertEqual(len(retained), len(meta))
        # Recent tail spans the newest blocks across multiple tail groups.
        recent_groups = recent_group_indices(group_spans, len(blocks), 10)
        self.assertEqual(recent_groups, [1, 2])
        self.assertIn(23, [span[0] for span in group_spans[-1]])
        expected_text = '\n\n'.join('\n'.join(block) for block in blocks)
        joined = '\n\n'.join(
            self.tok.decode(entry[0]) for entry in meta
        )
        self.assertEqual(joined, expected_text)

    def test_total_below_min_tokens_becomes_one_giant_group(self):
        blocks = self.short_blocks(6)
        meta = build_conversation_groups_with_meta(
            self.tok, blocks, window=2, min_tokens=1000
        )
        self.assertEqual(len(meta), 1)
        tokens, mask, block_spans = meta[0]
        self.assertLess(len(tokens), 1000)
        self.assertEqual(len(mask), len(tokens))
        self.assertEqual([span[0] for span in block_spans], list(range(6)))
        self.assert_group_coverage(meta, blocks)

    def test_trailing_partial_group_folds_with_min_tokens(self):
        blocks = self.short_blocks(14)
        meta = build_conversation_groups_with_meta(
            self.tok, blocks, window=4, min_tokens=35
        )
        self.assertEqual(len(meta), 2)
        self.assertEqual(
            [span[0] for span in meta[0][2]], list(range(8))
        )
        self.assertEqual(
            [span[0] for span in meta[1][2]], list(range(8, 14))
        )
        for tokens, _mask, _spans in meta:
            self.assertGreaterEqual(len(tokens), 35)
        self.assert_group_coverage(meta, blocks)

    def test_context_only_separators_stay_masked_after_merging(self):
        blocks = [
            ["User: q0", "Joe: a0"],
            ["prev:", "Joe: old", "train:", "User: q1", "Joe: a1"],
            ["User: q2", "Joe: a2"],
        ]
        meta = build_conversation_groups_with_meta(
            self.tok, blocks, window=2, min_tokens=1000
        )
        self.assertEqual(len(meta), 1)
        tokens, mask, block_spans = meta[0]
        self.assertEqual([span[0] for span in block_spans], [0, 1, 2])
        sep_tokens = self.tok.encode('\n\n')
        normal_before, contextual, normal_after = block_spans
        self.assertEqual(
            tokens[normal_before[2]:contextual[1]].tolist(), sep_tokens
        )
        self.assertTrue(
            np.all(mask[normal_before[2]:contextual[1]] == 0.0)
        )
        self.assertEqual(
            tokens[contextual[2]:normal_after[1]].tolist(), sep_tokens
        )
        self.assertTrue(
            np.all(mask[contextual[2]:normal_after[1]] == 0.0)
        )
        self.assertTrue(np.all(mask[normal_before[1]:normal_before[2]] == 1.0))
        self.assertTrue(np.all(mask[normal_after[1]:normal_after[2]] == 1.0))
        self.assertEqual(mask[contextual[1]], 0.0)
        self.assertEqual(mask[contextual[2] - 1], 1.0)


class SamplerInstrumentationTests(unittest.TestCase):
    def test_sampler_stats_tracks_recent_distinct_and_repeats(self):
        stats = SamplerStats(4)
        stats.record([True, False, True], [[0, 1], [1], [1]])
        self.assertEqual(stats.total_draws, 3)
        self.assertEqual(stats.recent_draws, 2)
        summary = stats.summary()
        self.assertIn("2/3 draws", summary)
        self.assertIn("distinct blocks 2/4", summary)
        self.assertIn("max block repeats 3", summary)

    def test_flat_coverage_indices_respect_window_bounds(self):
        spans = [(0, 5), (5, 10), (10, 15)]
        covered = _overlapping_flat_block_indices(spans, [0, 4, 9], 3)
        self.assertEqual(covered, [[0], [0, 1], [1, 2]])


if __name__ == "__main__":
    unittest.main()
