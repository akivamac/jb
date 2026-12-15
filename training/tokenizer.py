"""
BPE (Byte Pair Encoding) tokenizer.
Starts with individual characters, then iteratively merges the most frequent pairs.
Compatible interface with the old character-level tokenizer.
"""

import json
import re


class Tokenizer:
    # Standard reserved token recognized automatically when present in a vocab.
    # The current 2000-token corpus vocab does not contain it; rebuilding the
    # vocab with this token (and retraining experts/router) is required for an
    # OOV bucket that can decode to an explicit marker.
    UNK_TOKEN = '<unk>'

    def __init__(self, oov_policy='skip'):
        self.merges = []         # list of (str, str) merge pairs in order
        self.vocab = {}          # token string -> id
        self.id_to_token = {}    # id -> token string
        self.size = 0
        self.unk_token = self.UNK_TOKEN
        self.unk_id = None
        # OOV characters were previously mapped to ID 0, which is the real
        # newline token in data/tokenizer.json. Default policy is explicit
        # skipping; 'raise' rejects OOV text, and 'unk' uses a reserved token
        # if the loaded/built vocab contains one.
        if oov_policy not in ('skip', 'raise', 'unk'):
            raise ValueError(f"invalid oov_policy: {oov_policy!r}")
        self.oov_policy = oov_policy

        # Backward compat aliases used by server.py
        self.char_to_id = self.vocab
        self.id_to_char = self.id_to_token

    def build(self, text, vocab_size=2000):
        """Build BPE vocabulary from training text."""
        # Start with all unique characters as base vocab
        chars = sorted(set(text))
        if not chars:
            raise ValueError("cannot build tokenizer from empty text")
        if len(chars) > vocab_size:
            raise ValueError(
                f"vocab_size={vocab_size} is smaller than the {len(chars)} unique base characters"
            )
        self.vocab = {c: i for i, c in enumerate(chars)}
        self.id_to_token = {i: c for i, c in enumerate(chars)}
        self.merges = []
        self._encode_cache = {}
        self._merge_ranks = {}
        next_id = len(chars)

        # Pre-tokenize: split into words (keeps spaces attached to following word)
        # This prevents merges across word boundaries
        words = re.findall(r'\S+|\s', text)

        # Represent each word as a tuple of characters
        word_freqs = {}
        for word in words:
            key = tuple(word)
            word_freqs[key] = word_freqs.get(key, 0) + 1

        num_merges = vocab_size - len(chars)
        print(f"Base vocab: {len(chars)} chars, planning {num_merges} merges")

        for step in range(num_merges):
            # Count all adjacent pairs
            pair_counts = {}
            for word, freq in word_freqs.items():
                for i in range(len(word) - 1):
                    pair = (word[i], word[i + 1])
                    pair_counts[pair] = pair_counts.get(pair, 0) + freq

            if not pair_counts:
                break

            # Find most frequent pair
            best_pair = max(pair_counts, key=pair_counts.get)
            best_count = pair_counts[best_pair]

            if best_count < 2:
                break

            # Merge the pair. If the merged string already exists (possible
            # through a different decomposition), reuse its ID so token IDs
            # stay unique and contiguous.
            merged = best_pair[0] + best_pair[1]
            self.merges.append(best_pair)
            if merged not in self.vocab:
                if next_id >= vocab_size:
                    break
                self.vocab[merged] = next_id
                self.id_to_token[next_id] = merged
                next_id += 1

            # Update word_freqs: apply merge to all words
            new_word_freqs = {}
            for word, freq in word_freqs.items():
                new_word = self._apply_merge(word, best_pair, merged)
                new_word_freqs[new_word] = new_word_freqs.get(new_word, 0) + freq
            word_freqs = new_word_freqs

            if (step + 1) % 200 == 0:
                print(f"  merge {step + 1}/{num_merges}: '{best_pair[0]}' + '{best_pair[1]}' -> '{merged}' (count={best_count})")

        self.size = next_id
        self._encode_cache = {}
        self._merge_ranks = {pair: i for i, pair in enumerate(self.merges)}
        self.unk_id = self.vocab.get(self.unk_token)
        # Re-sync aliases
        self.char_to_id = self.vocab
        self.id_to_char = self.id_to_token
        print(f"Vocab size: {self.size} tokens ({len(chars)} chars + {len(self.merges)} merges)")

    def _apply_merge(self, word, pair, merged):
        """Apply a single merge to a word tuple."""
        new_word = []
        i = 0
        while i < len(word):
            if i < len(word) - 1 and word[i] == pair[0] and word[i + 1] == pair[1]:
                new_word.append(merged)
                i += 2
            else:
                new_word.append(word[i])
                i += 1
        return tuple(new_word)

    def _build_merge_ranks(self):
        """Build a lookup: (a, b) -> merge rank (lower = applied first)."""
        self._merge_ranks = {pair: i for i, pair in enumerate(self.merges)}

    def _encode_chunk(self, chunk):
        """Merge a single pre-tokenized chunk and return its token strings."""
        if chunk in self._encode_cache:
            return self._encode_cache[chunk]

        tokens = list(chunk)

        while len(tokens) > 1:
            # Find the pair with the lowest merge rank
            best_rank = None
            best_i = -1
            for i in range(len(tokens) - 1):
                pair = (tokens[i], tokens[i + 1])
                rank = self._merge_ranks.get(pair)
                if rank is not None and (best_rank is None or rank < best_rank):
                    best_rank = rank
                    best_i = i

            if best_rank is None:
                break  # no more merges applicable

            # Merge the best pair
            tokens[best_i] = tokens[best_i] + tokens[best_i + 1]
            del tokens[best_i + 1]

        result = tuple(tokens)
        self._encode_cache[chunk] = result
        return result

    def _token_to_id(self, token, oov_policy):
        token_id = self.vocab.get(token)
        if token_id is not None:
            return token_id
        if self.unk_id is not None:
            return self.unk_id
        if oov_policy == 'skip':
            return None
        if oov_policy in ('raise', 'unk'):
            raise ValueError(
                f"Tokenizer OOV: {token!r} is not in the vocabulary and no reserved UNK token exists"
            )
        raise ValueError(f"invalid oov_policy: {oov_policy!r}")

    def encode(self, text, oov_policy=None):
        """Encode a string into a list of token IDs.

        Out-of-vocabulary characters are handled explicitly (never mapped to
        ID 0). By default they are skipped; pass oov_policy='raise' to fail.
        If the vocabulary contains a reserved '<unk>' token, OOV text maps to
        it. Existing model/router vocabularies do not reserve UNK, so a vocab
        rebuild and retrain are required to add a real UNK token.
        """
        if not text:
            return []
        policy = self.oov_policy if oov_policy is None else oov_policy
        if policy not in ('skip', 'raise', 'unk'):
            raise ValueError(f"invalid oov_policy: {policy!r}")

        # Lazy-init merge ranks and cache
        if not hasattr(self, '_merge_ranks'):
            self._build_merge_ranks()
        if not hasattr(self, '_encode_cache'):
            self._encode_cache = {}

        chunks = re.findall(r'\S+|\s', text)
        ids = []
        for chunk in chunks:
            for token in self._encode_chunk(chunk):
                token_id = self._token_to_id(token, policy)
                if token_id is not None:
                    ids.append(token_id)
        return ids

    def decode(self, ids):
        """Decode a list of token IDs back to a string."""
        return ''.join(self.id_to_token.get(i, '?') for i in ids)

    def _validate_vocab(self, vocab, id_to_token):
        if not vocab or not id_to_token:
            raise ValueError("tokenizer vocab is empty")
        if len(vocab) != len(id_to_token):
            raise ValueError("tokenizer vocab and id_to_token sizes differ")
        if len(set(vocab.values())) != len(vocab):
            raise ValueError("tokenizer vocab contains duplicate IDs")
        if len(set(id_to_token.values())) != len(id_to_token):
            raise ValueError("tokenizer id_to_token contains duplicate token strings")
        expected_ids = set(range(len(vocab)))
        if set(vocab.values()) != expected_ids or set(id_to_token.keys()) != expected_ids:
            raise ValueError("tokenizer token IDs must be contiguous starting at 0")
        for token, token_id in vocab.items():
            if id_to_token.get(token_id) != token:
                raise ValueError(f"tokenizer vocab/id_to_token mismatch at ID {token_id}")

    def save(self, path):
        self._validate_vocab(self.vocab, self.id_to_token)
        data = {
            'type': 'bpe',
            'merges': self.merges,
            'vocab': self.vocab,
            'id_to_token': {str(k): v for k, v in self.id_to_token.items()},
        }
        with open(path, 'w') as f:
            json.dump(data, f)
        print(f"Tokenizer saved to {path}")

    def load(self, path):
        with open(path) as f:
            data = json.load(f)

        if data.get('type') == 'bpe':
            merges = [tuple(m) for m in data['merges']]
            vocab = data['vocab']
            id_to_token = {int(k): v for k, v in data['id_to_token'].items()}
        else:
            # Backward compat: load old char-level format
            merges = []
            vocab = data['char_to_id']
            id_to_token = {int(k): v for k, v in data['id_to_char'].items()}

        self._validate_vocab(vocab, id_to_token)
        self.merges = merges
        self.vocab = vocab
        self.id_to_token = id_to_token
        self.size = len(self.vocab)
        self.unk_id = self.vocab.get(self.unk_token)
        self._encode_cache = {}
        self._merge_ranks = {pair: i for i, pair in enumerate(self.merges)}
        # Re-sync aliases
        self.char_to_id = self.vocab
        self.id_to_char = self.id_to_token
