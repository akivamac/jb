"""Helpers for encoding training corpora with optional context-only segments."""

import numpy as np


def _split_blocks(raw):
    blocks = []
    current = []
    for line in raw.splitlines():
        if not line.strip():
            if current:
                blocks.append(current)
                current = []
        else:
            current.append(line.strip())
    if current:
        blocks.append(current)
    return blocks


def _context_parts(lines, block_number):
    markers = [
        (index, line.lower())
        for index, line in enumerate(lines)
        if line.lower().startswith(('prev:', 'train:'))
    ]
    if not markers:
        return None

    if any(line not in ('prev:', 'train:') for _, line in markers):
        raise ValueError(f"Block {block_number}: prev:/train: markers must be standalone lines")
    if (len(markers) != 2 or markers[0][1] != 'prev:'
            or markers[1][1] != 'train:'):
        raise ValueError(f"Block {block_number}: expected one prev: section followed by one train: section")

    prev_index, train_index = markers[0][0], markers[1][0]
    if prev_index != 0:
        raise ValueError(
            f"Block {block_number}: content before prev: marker is not allowed"
        )
    prev_lines = lines[prev_index + 1:train_index]
    train_lines = lines[train_index + 1:]
    if not prev_lines or not train_lines:
        raise ValueError(f"Block {block_number}: prev: and train: sections must both contain content")
    return '\n'.join(prev_lines), '\n'.join(train_lines)


def encode_training_data(tokenizer, raw):
    """Return token IDs and a next-token loss mask for a raw training corpus.

    In a block with ``prev:`` and ``train:`` markers, prior content and both
    markers are encoded as context only. Only tokens in the train section are
    assigned a loss mask of 1. Legacy corpora retain their original encoding
    and train on every token.
    """
    blocks = _split_blocks(raw)
    parsed = [
        _context_parts(block, index)
        for index, block in enumerate(blocks, start=1)
    ]
    if not any(parts is not None for parts in parsed):
        tokens = tokenizer.encode(raw)
        return (
            np.asarray(tokens, dtype=np.int32),
            np.ones(len(tokens), dtype=np.float32),
        )

    token_blocks = []
    mask_blocks = []
    for block, parts in zip(blocks, parsed):
        if parts is None:
            block_text = '\n'.join(block)
            tokens = tokenizer.encode(block_text)
            token_blocks.append(tokens)
            mask_blocks.append(np.ones(len(tokens), dtype=np.float32))
            continue

        prev_text, train_text = parts
        prefix = f'prev:\n{prev_text}\ntrain:\n'
        prefix_tokens = tokenizer.encode(prefix)
        train_tokens = tokenizer.encode(train_text)
        token_blocks.append(prefix_tokens + train_tokens)
        mask_blocks.append(np.concatenate((
            np.zeros(len(prefix_tokens), dtype=np.float32),
            np.ones(len(train_tokens), dtype=np.float32),
        )))

    all_tokens = []
    all_masks = []
    for index, (tokens, mask) in enumerate(zip(token_blocks, mask_blocks)):
        if index:
            separator = tokenizer.encode('\n\n')
            all_tokens.extend(separator)
            previous_is_context = parsed[index - 1] is not None
            current_is_context = parsed[index] is not None
            separator_mask = 0.0 if previous_is_context or current_is_context else 1.0
            all_masks.extend([separator_mask] * len(separator))
        all_tokens.extend(tokens)
        all_masks.extend(mask.tolist())

    return np.asarray(all_tokens, dtype=np.int32), np.asarray(all_masks, dtype=np.float32)
