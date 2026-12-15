import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from corpus import encode_training_data
from model import JoeBrain
from tokenizer import Tokenizer
from train_expert import build_conversation_groups


class EncodeTrainingDataTests(unittest.TestCase):
    def setUp(self):
        self.tokenizer = Tokenizer()
        self.tokenizer.build(
            "prev:\nJoe: I gave the wrong answer.\n"
            "User: That is not right.\ntrain:\n"
            "User: Can you correct it?\nJoe: I am sorry. Here is the correction.\n"
        )

    def test_context_is_encoded_but_only_train_content_is_loss_bearing(self):
        prefix = (
            "prev:\nJoe: I gave the wrong answer.\n"
            "User: That is not right.\ntrain:\n"
        )
        training = "User: Can you correct it?\nJoe: I am sorry. Here is the correction."
        tokens, mask = encode_training_data(
            self.tokenizer, f"{prefix}{training}"
        )
        prefix_length = len(self.tokenizer.encode(prefix))

        self.assertEqual(self.tokenizer.decode(tokens), f"{prefix}{training}")
        self.assertTrue(np.all(mask[:prefix_length] == 0))
        self.assertTrue(np.all(mask[prefix_length:] == 1))

    def test_next_token_training_uses_context_and_backpropagates_only_train(self):
        prefix = (
            "prev:\nJoe: I gave the wrong answer.\n"
            "User: That is not right.\ntrain:\n"
        )
        training = "User: Can you correct it?\nJoe: I am sorry. Here is the correction."
        tokens, token_mask = encode_training_data(
            self.tokenizer, f"{prefix}{training}"
        )
        seq_len = len(tokens) - 1
        prefix_length = len(self.tokenizer.encode(prefix))
        model = JoeBrain(
            vocab_size=self.tokenizer.size,
            embed_dim=8,
            n_heads=2,
            n_layers=1,
            seq_len=seq_len,
        )

        inputs = tokens[:-1][None, :]
        targets = tokens[1:][None, :]
        loss_mask = token_mask[1:][None, :]
        logits, cache = model.forward(inputs)
        loss, gradients = model.loss(logits, targets, mask=loss_mask)
        model.backward(gradients, cache)

        self.assertTrue(np.isfinite(loss))
        self.assertTrue(np.all(gradients[:, :prefix_length - 1, :] == 0))
        self.assertTrue(np.any(gradients[:, prefix_length - 1:, :] != 0))

    def test_mixed_legacy_and_context_blocks_keep_expected_masks(self):
        legacy = "User: Hello.\nJoe: Hi!"
        contextual = (
            "prev:\nJoe: I gave the wrong answer.\n"
            "train:\nUser: Can you correct it?\nJoe: Sorry."
        )
        tokens, mask = encode_training_data(
            self.tokenizer, f"{legacy}\n\n{contextual}"
        )
        legacy_length = len(self.tokenizer.encode(legacy))
        separator_length = len(self.tokenizer.encode("\n\n"))
        prefix = (
            "prev:\nJoe: I gave the wrong answer.\n"
            "train:\n"
        )
        context_prefix_length = len(self.tokenizer.encode(prefix))

        np.testing.assert_array_equal(
            tokens[:legacy_length], self.tokenizer.encode(legacy)
        )
        self.assertTrue(np.all(mask[:legacy_length] == 1))
        self.assertTrue(np.all(mask[legacy_length:legacy_length + separator_length] == 0))
        context_start = legacy_length + separator_length
        self.assertTrue(np.all(
            mask[context_start:context_start + context_prefix_length] == 0
        ))
        self.assertTrue(np.all(mask[context_start + context_prefix_length:] == 1))

    def test_legacy_corpus_keeps_original_encoding_and_loss_behavior(self):
        raw = "User: Hello.\nJoe: Hi!\n\nUser: Bye.\nJoe: See you."
        tokens, mask = encode_training_data(self.tokenizer, raw)

        np.testing.assert_array_equal(tokens, self.tokenizer.encode(raw))
        self.assertTrue(np.all(mask == 1))

    def test_malformed_context_markers_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "expected one prev"):
            encode_training_data(self.tokenizer, "prev:\nJoe: Earlier answer.")

        with self.assertRaisesRegex(ValueError, "standalone lines"):
            encode_training_data(
                self.tokenizer,
                "prev: Earlier answer\ntrain:\nUser: Correct it.\nJoe: Sorry.",
            )

    def test_content_before_prev_marker_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "before prev: marker"):
            encode_training_data(
                self.tokenizer,
                "Stray heading\nprev:\nJoe: Earlier answer.\n"
                "train:\nUser: Correct it.\nJoe: Sorry.",
            )

    def _conversation_tokenizer(self):
        tokenizer = Tokenizer()
        tokenizer.build(
            "User: hi\nJoe: hello\nUser: next\nJoe: bye\n"
            "prev:\nJoe: wrong answer\ntrain:\n"
            "User: correct it\nJoe: correction\n"
        )
        return tokenizer

    def test_conversation_groups_preserve_lines_and_separate_blocks(self):
        tok = self._conversation_tokenizer()
        blocks = [
            ["User: hi", "Joe: hello"],
            ["User: next", "Joe: bye"],
        ]
        groups = build_conversation_groups(tok, blocks, window=2)
        self.assertEqual(len(groups), 1)
        tokens, mask = groups[0]
        self.assertEqual(
            tok.decode(tokens),
            "User: hi\nJoe: hello\n\nUser: next\nJoe: bye",
        )
        self.assertTrue(np.all(mask == 1))

    def test_conversation_groups_keep_context_masks(self):
        tok = self._conversation_tokenizer()
        blocks = [
            ["User: hi", "Joe: hello"],
            [
                "prev:", "Joe: wrong answer", "train:",
                "User: correct it", "Joe: correction",
            ],
        ]
        groups = build_conversation_groups(tok, blocks, window=2)
        tokens, mask = groups[0]
        decoded = tok.decode(tokens)
        self.assertIn("User: hi\nJoe: hello\n\nprev:\nJoe: wrong answer\ntrain:\n", decoded)
        legacy_len = len(tok.encode("User: hi\nJoe: hello"))
        separator_len = len(tok.encode("\n\n"))
        context_prefix_len = len(tok.encode(
            "prev:\nJoe: wrong answer\ntrain:\n"
        ))
        self.assertTrue(np.all(mask[:legacy_len] == 1))
        self.assertTrue(np.all(
            mask[legacy_len:legacy_len + separator_len] == 0
        ))
        self.assertTrue(np.all(
            mask[legacy_len + separator_len:legacy_len + separator_len + context_prefix_len] == 0
        ))
        self.assertTrue(np.all(
            mask[legacy_len + separator_len + context_prefix_len:] == 1
        ))

    def test_loss_mask_ignores_context_targets_and_gradients(self):
        model = JoeBrain(
            vocab_size=8, embed_dim=4, n_heads=1, n_layers=1, seq_len=3
        )
        logits = np.array([[[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]] * 3])
        targets = np.array([[1, 2, 3]])
        mask = np.array([[0.0, 0.0, 1.0]])
        changed_context_targets = np.array([[4, 5, 3]])

        loss, gradients = model.loss(logits, targets, mask=mask)
        changed_loss, _ = model.loss(logits, changed_context_targets, mask=mask)

        self.assertEqual(loss, changed_loss)
        self.assertTrue(np.all(gradients[:, :2, :] == 0))
        self.assertTrue(np.any(gradients[:, 2, :] != 0))


if __name__ == "__main__":
    unittest.main()
