import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from chat_mini_joe import stream_reply
from mini_model import MiniBigramModel


class MiniJoeChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = MiniBigramModel.load()

    def test_streamed_pieces_match_the_final_reply(self):
        pieces = []
        question = "how are you"
        seed = 12
        reply = stream_reply(self.model, question, pieces.append, seed=seed)
        self.assertTrue(pieces)
        self.assertEqual("".join(pieces), reply)
        self.assertEqual(reply, self.model.generate(question, seed=seed))


if __name__ == "__main__":
    unittest.main()
