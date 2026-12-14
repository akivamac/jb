import os
import tempfile
import unittest

from training.model import JoeBrain


class ModelSaveTests(unittest.TestCase):
    def test_npz_checkpoint_save_and_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "small.npz")
            model = JoeBrain(vocab_size=16, embed_dim=8, n_heads=2, n_layers=1, seq_len=8)
            model.t = 7

            model.save(path)
            loaded = JoeBrain.load(path)

            self.assertEqual(loaded.t, 7)
            self.assertEqual(loaded.T, 8)
            self.assertEqual(set(loaded.p), set(model.p))


if __name__ == "__main__":
    unittest.main()
