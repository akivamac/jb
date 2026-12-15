"""
RouterNet — classifier that maps user messages to expert probabilities.

Architecture: Embedding → MeanPool → 2-layer MLP → Softmax
"""

import numpy as np
import os


class RouterNet:
    def __init__(self, vocab_size=2000, embed_dim=128, n_experts=10, seq_len=64, pad_id=-1):
        self.V = vocab_size
        self.C = embed_dim
        self.N = n_experts
        self.T = seq_len
        self.pad_id = int(pad_id)

        scale = np.sqrt(2.0 / (vocab_size + embed_dim))
        # D = pooled width (mean + max concatenation)
        D = 2 * embed_dim
        self.p = {
            'wte': (np.random.randn(vocab_size, embed_dim) * scale).astype(np.float32),
            'wpe': (np.random.randn(seq_len, embed_dim) * 0.02).astype(np.float32),
            'ln1_g': np.ones(D, dtype=np.float32),
            'ln1_b': np.zeros(D, dtype=np.float32),
            'fc1_w': (np.random.randn(D, D) * np.sqrt(2.0 / D)).astype(np.float32),
            'fc1_b': np.zeros(D, dtype=np.float32),
            'ln2_g': np.ones(D, dtype=np.float32),
            'ln2_b': np.zeros(D, dtype=np.float32),
            'fc2_w': (np.random.randn(D, D) * np.sqrt(2.0 / D)).astype(np.float32),
            'fc2_b': np.zeros(D, dtype=np.float32),
            'out_w': (np.random.randn(D, n_experts) * np.sqrt(2.0 / D)).astype(np.float32),
            'out_b': np.zeros(n_experts, dtype=np.float32),
        }

        self.m = {k: np.zeros_like(v) for k, v in self.p.items()}
        self.v = {k: np.zeros_like(v) for k, v in self.p.items()}
        self.t = 0

    def forward(self, idx):
        idx = np.asarray(idx, dtype=np.int32)
        if idx.ndim != 1:
            idx = idx.reshape(-1)
        T = len(idx)
        if T > self.T:
            idx = idx[:self.T]
            T = self.T

        if T == 0:
            h = np.zeros(2 * self.C, dtype=np.float32)
        else:
            # Padding is explicit via pad_id (default -1). Token ID 0 is the
            # real newline token and must not be masked. Legacy checkpoints
            # without __pad_id__ load with pad_id=0 to preserve their trained
            # behavior until retrained.
            mask = (idx != self.pad_id)
            safe_idx = np.where(mask, idx, 0).astype(np.int32)
            real_ids = idx[mask]
            if real_ids.size:
                if int(real_ids.min()) < 0 or int(real_ids.max()) >= self.V:
                    raise ValueError(
                        f"token ID out of range for router vocab size {self.V}: "
                        f"min={int(real_ids.min())}, max={int(real_ids.max())}"
                    )
            x = self.p['wte'][safe_idx] + self.p['wpe'][:T]
            if not mask.any():
                h_mean = np.zeros(self.C, dtype=np.float32)
                h_max = np.zeros(self.C, dtype=np.float32)
            elif mask.all():
                h_mean = x.mean(axis=0)
                h_max = x.max(axis=0)
            else:
                mask_f = mask.astype(np.float32)
                n = mask_f.sum()
                # Mean pooling (masked)
                h_mean = (x * mask_f[:, None]).sum(axis=0) / n
                # Max pooling (masked): pad real tokens with -inf so padding is ignored
                x_masked = np.where(mask[:, None], x, -1e9)
                h_max = x_masked.max(axis=0)
            h = np.concatenate([h_mean, h_max])

        # Block 1: LN + FC + ReLU + residual
        mean = h.mean()
        var = h.var()
        h1 = (h - mean) / np.sqrt(var + 1e-5) * self.p['ln1_g'] + self.p['ln1_b']
        z1 = np.maximum(h1 @ self.p['fc1_w'] + self.p['fc1_b'], 0)
        h = h + z1

        # Block 2: LN + FC + ReLU + residual
        mean = h.mean()
        var = h.var()
        h2 = (h - mean) / np.sqrt(var + 1e-5) * self.p['ln2_g'] + self.p['ln2_b']
        z2 = np.maximum(h2 @ self.p['fc2_w'] + self.p['fc2_b'], 0)
        h = h + z2

        # Output
        logits = h @ self.p['out_w'] + self.p['out_b']
        return logits

    def predict(self, idx):
        logits = self.forward(idx)
        logits = logits - np.max(logits)
        probs = np.exp(logits)
        probs /= probs.sum() + 1e-12
        return probs

    def save(self, path):
        # Always keep the .npz suffix on the temp file because numpy appends
        # .npz to names that lack it. The final os.replace can then target any
        # path, including one without a .npz extension.
        tmp = (path[:-4] + ".tmp.npz") if path.endswith('.npz') else (path + ".tmp.npz")
        arrays = {
            '__vocab_size__': np.array(self.V),
            '__embed_dim__': np.array(self.C),
            '__n_experts__': np.array(self.N),
            '__seq_len__': np.array(self.T),
            '__adam_t__': np.array(self.t),
            '__pad_id__': np.array(self.pad_id, dtype=np.int64),
        }
        for k, v in self.p.items():
            arrays[f'p_{k}'] = v
        for k, v in self.m.items():
            arrays[f'm_{k}'] = v
        for k, v in self.v.items():
            arrays[f'v_{k}'] = v

        np.savez_compressed(tmp, **arrays)
        with open(tmp, 'rb') as checkpoint_file:
            os.fsync(checkpoint_file.fileno())
        import zipfile
        z = zipfile.ZipFile(tmp)
        bad = z.testzip()
        z.close()
        if bad is not None:
            os.remove(tmp)
            raise IOError(f"write failed at {bad}")
        os.replace(tmp, path)
        directory = os.path.dirname(os.path.abspath(path))
        dir_fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)

    @classmethod
    def load(cls, path):
        with np.load(path, allow_pickle=False) as data:
            files = set(data.files)
            required_meta = (
                '__vocab_size__', '__embed_dim__', '__n_experts__', '__seq_len__', '__adam_t__'
            )
            missing_meta = [k for k in required_meta if k not in files]
            if missing_meta:
                raise ValueError(f"RouterNet checkpoint {path} missing metadata: {missing_meta}")

            def meta_int(key):
                arr = np.asarray(data[key])
                if arr.size != 1:
                    raise ValueError(f"RouterNet metadata {key} must be scalar")
                return int(arr.reshape(()))

            V = meta_int('__vocab_size__')
            C = meta_int('__embed_dim__')
            N = meta_int('__n_experts__')
            T = meta_int('__seq_len__')
            if V <= 0 or C <= 0 or N <= 0 or T <= 0:
                raise ValueError(f"RouterNet checkpoint has invalid dimensions: V={V}, C={C}, N={N}, T={T}")

            legacy_pad = '__pad_id__' not in files
            pad_id = 0 if legacy_pad else meta_int('__pad_id__')

            model = cls(V, C, N, T, pad_id=pad_id)
            model.t = meta_int('__adam_t__')

            for prefix, target in (('p_', model.p), ('m_', model.m), ('v_', model.v)):
                for name, expected in target.items():
                    key = prefix + name
                    if key not in files:
                        raise ValueError(f"RouterNet checkpoint {path} missing parameter: {key}")
                    arr = np.asarray(data[key])
                    if arr.shape != expected.shape:
                        raise ValueError(
                            f"RouterNet checkpoint {path} parameter {key} shape {arr.shape} "
                            f"does not match expected {expected.shape}"
                        )
                    target[name] = arr.astype(np.float32, copy=True)

        if legacy_pad:
            print(
                "[RouterNet] note: checkpoint has no __pad_id__; using legacy ID 0 padding mask. "
                "Retrain router to treat token 0 as a real token."
            )
        return model

    def count_params(self):
        return sum(v.size for v in self.p.values())
