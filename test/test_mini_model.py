import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mini_model import MiniBigramModel, MiniTokenizer, TOP_K, benchmark, load_pairs


class MiniModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tokenizer = MiniTokenizer()
        cls.pairs = load_pairs()
        cls.model = MiniBigramModel(cls.tokenizer)
        cls.model.train(cls.pairs)

    def test_owns_small_vocabulary_and_round_trips_greetings(self):
        self.assertLess(len(self.tokenizer.TOKENS), 50)
        self.assertEqual(len(self.tokenizer.TOKENS), 49)
        for greeting in ("hi", "hey", "hoohaha"):
            self.assertEqual(
                self.tokenizer.decode(self.tokenizer.encode_output(greeting)),
                greeting,
            )
        self.assertEqual(len(self.pairs), 100)
        self.assertIn("hoohaha", {answer for _, answer in self.pairs})

    def test_context_window_matches_longest_training_pair(self):
        expected = max(
            len(self.tokenizer.encode(question))
            + len(self.tokenizer.encode_output(answer))
            + 2
            for question, answer in self.pairs
        )
        self.assertEqual(self.model.max_context_tokens, expected)

    def test_top_k_is_always_fifteen(self):
        self.assertEqual(TOP_K, 15)
        context = self.tokenizer.token_to_id["input:hi"]
        self.assertEqual(
            len(self.model._top_k_candidates(self.model.weights[context])), 15
        )

    def test_current_question_generates_varied_greetings(self):
        samples = {
            self.model.generate(question, seed=seed)
            for question, _ in self.pairs
            for seed in range(3)
        }
        self.assertIn("hi", samples)
        self.assertIn("hey", samples)
        self.assertIn("hoohaha", samples)

    def test_full_question_context_combines_each_token(self):
        hello = self.tokenizer.token_to_id["input:hello"]
        what = self.tokenizer.token_to_id["input:what"]
        old_hello = self.model.weights[hello]
        old_what = self.model.weights[what]
        try:
            self.model.weights[hello] = [0.0] * len(self.tokenizer.TOKENS)
            self.model.weights[what] = [0.0] * len(self.tokenizer.TOKENS)
            self.model.weights[hello][0] = 2.0
            self.model.weights[what][0] = 4.0
            question_ids = self.tokenizer.encode("hello what")
            self.assertEqual(self.model._context_logits(question_ids)[0], 3.0)
        finally:
            self.model.weights[hello] = old_hello
            self.model.weights[what] = old_what

    def test_benchmark_reports_throughput(self):
        result = benchmark(self.model, self.pairs, iterations=1, top_k_iterations=5)
        self.assertGreater(result["tokens_per_second"], 0)
        self.assertGreater(result["top_k_selection_ms_per_step"], 0)
        self.assertGreater(result["top_k_steps_per_second"], 0)
        self.assertEqual(result["max_context_tokens"], self.model.max_context_tokens)


if __name__ == "__main__":
    unittest.main()
