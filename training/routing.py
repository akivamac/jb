"""Shared routing policy used by server.py and router evaluation.

The router model still supplies the class probabilities, but this module keeps
small, testable post-processing rules in one place:

* punctuation-only messages fall back to ``knowledge`` instead of greeting;
* if a message starts with a greeting prefix (``hi, ...``, ``hey joe, ...``)
  and the model still picks ``greeting``, the remainder is classified on its
  own and the result is blended 50/50 with greeting so mixed prompts do not
  collapse to a pure greeting response;
* top-1/top-2 selection and squared-weight normalization match the chat
  server's serving behavior.
"""

import re

import numpy as np

DEFAULT_EXPERT_NAMES = (
    'greeting', 'emotion', 'knowledge', 'coding', 'cot',
    'python', 'horse', 'fish', 'reptiles', 'tree',
)
SEQ_LEN = 64
GREETING_BLEND_WEIGHT = 0.5
MIN_REMAINDER_TOP_PROB = 0.15

_GREETING_PREFIX_RE = re.compile(
    r"""^\s*(?:
        (?:hi|hey|hello|hiya|howdy|greetings|yo|sup)
        (?:\s+(?:joe|there|everyone|all|friend|buddy))?(?=\s|[,!?.;:\-–—]|$)
        |
        (?:good\s+(?:morning|afternoon|evening|day))
        (?:\s+(?:joe|there|everyone|all|friend|buddy))?
    )
    \s*[,!?.;:\-–—]*\s*""",
    re.IGNORECASE | re.VERBOSE,
)

_PURE_GREETING_REMAINDER_RE = re.compile(
    r"""^(?:
        (?:joe|there|everyone|all|friend|buddy|mate|folks|y'all)
        | how\s+(?:are|is|r)\s+(?:you|u|things|it|everything)
          (?:\s+(?:doing|going|today|now))?\??
        | how(?:'s|’s|s)\s+(?:it\s+going|things|life|everything)\??
        | how\s+have\s+you\s+been\??
        | how\s+do\s+you\s+do\??
        | what(?:'s|’s|s)?\s+up\??
        | what\s+is\s+up\??
        | what(?:'s|’s|s)?\s+new\??
        | (?:thanks|thank\s+you|thx|ok|okay|great|nice|good|fine|cool|
           alright|yes|yeah|no|nope|sure)\b.*
    )$""",
    re.IGNORECASE | re.VERBOSE,
)

_GENERIC_CONTENT_QUESTION_RE = re.compile(
    r"""^(?:what\s+is|what\s+are|what(?:'s|’s|s))\s+
        (?:something|that|this|it|those|these|that\s+thing|this\s+thing)
        (?:\s+(?:for|used\s+for))?\s*[?!.]*$""",
    re.IGNORECASE | re.VERBOSE,
)


def has_alphanumeric(text):
    """Return True when *text* contains at least one letter or digit."""
    return any(ch.isalnum() for ch in (text or ''))


def split_greeting_prefix(message):
    """Split a leading greeting from *message*.

    Returns ``(prefix, remainder)``. When no greeting prefix is present,
    returns ``(None, message)``. The prefix includes following punctuation and
    whitespace so the remainder can be classified on its own.
    """
    if not isinstance(message, str):
        return None, ''
    match = _GREETING_PREFIX_RE.match(message)
    if not match or match.end() == 0:
        return None, message
    prefix = match.group(0).strip()
    remainder = message[match.end():].strip()
    return prefix or None, remainder


def is_pure_greeting_remainder(remainder):
    """True for pleasantries like ``how are you?`` or ``there`` after a hello."""
    text = (remainder or '').strip().lower()
    text = re.sub(r'[\s!?.,;:]+$', '', text).strip()
    if not text:
        return True
    return bool(_PURE_GREETING_REMAINDER_RE.fullmatch(text))


def is_generic_content_question(text):
    """True for topic-free questions like ``what is that?`` or ``what is something?``."""
    return bool(_GENERIC_CONTENT_QUESTION_RE.fullmatch((text or '').strip()))


def normalize_probs(probs, n_classes):
    """Return a finite, normalized probability vector of length *n_classes*."""
    values = np.asarray(probs, dtype=np.float64).reshape(-1)
    if values.size != n_classes:
        values = np.resize(values, n_classes).astype(np.float64)
    if not np.all(np.isfinite(values)):
        return np.full(n_classes, 1.0 / n_classes, dtype=np.float64)
    values = np.clip(values, 0.0, None)
    total = float(values.sum())
    if total <= 0.0:
        return np.full(n_classes, 1.0 / n_classes, dtype=np.float64)
    return values / total


def select_experts(probs, expert_names, available=None):
    """Apply the server's top-1/top-2 selection and squared weight normalization."""
    names = list(expert_names)
    values = normalize_probs(probs, len(names))
    order = values.argsort()[::-1]
    top_prob = float(values[order[0]]) if order.size else 0.0
    if top_prob > 0.7:
        k = 1
    elif len(order) > 1 and float(values[order[1]]) > 0.15:
        k = 2
    else:
        k = 1

    selected = []
    for i in order[:k]:
        name = names[int(i)]
        if available is None or name in available:
            selected.append((name, float(values[int(i)])))
    if not selected:
        fallback = 'cot' if (available is None or 'cot' in available) else (
            next(iter(available)) if available else names[0])
        selected = [(fallback, 1.0)]

    total_w = sum(w ** 2 for _, w in selected)
    if total_w <= 0.0:
        equal = 1.0 / len(selected)
        return [(name, equal) for name, _ in selected]
    return [(name, (w ** 2) / total_w) for name, w in selected]


def _predict_probs(model, tokenizer, text, n_classes):
    ids = tokenizer.encode(text.lower())[:SEQ_LEN]
    if not ids:
        return None
    return normalize_probs(model.predict(ids), n_classes)


def route_message_details(model, tokenizer, message, expert_names=None,
                          available=None):
    """Route *message* and return ``(selected, top_dict, info)``.

    ``selected`` is the final ``[(name, weight), ...]`` list ready for
    blending, ``top_dict`` holds the effective top-3 probabilities, and
    ``info`` records whether a fallback rule fired.
    """
    names = list(expert_names or DEFAULT_EXPERT_NAMES)
    n_classes = len(names)
    text = (message or '').strip()
    info = {'fallback': None}

    if not text:
        info['fallback'] = 'empty'
        selected = [('cot', 1.0)] if (available is None or 'cot' in available) else [
            (next(iter(available)), 1.0) if available else (names[0], 1.0)]
        return selected, {}, info

    # Punctuation-only input ("...", "???") has no useful content signal.
    # Fall back to knowledge (or cot if knowledge is unavailable).
    if not has_alphanumeric(text):
        fallback = None
        for candidate in ('knowledge', 'cot'):
            if candidate in names and (available is None or candidate in available):
                fallback = candidate
                break
        if fallback is None:
            fallback = next(iter(available)) if available else names[0]
        info['fallback'] = 'punctuation'
        return [(fallback, 1.0)], {fallback: 1.0}, info

    # Topic-free "what is that/this/it/something?" questions have no domain
    # keyword, so route them to knowledge rather than a random expert (e.g.
    # cot when "what is that in km/h?" dominates the raw corpus).
    if is_generic_content_question(text):
        for candidate in ('knowledge', 'cot'):
            if candidate in names and (available is None or candidate in available):
                info['fallback'] = 'generic_knowledge'
                info['question'] = text
                return [(candidate, 1.0)], {candidate: 1.0}, info

    probs = _predict_probs(model, tokenizer, text, n_classes)
    if probs is None:
        info['fallback'] = 'empty_tokens'
        fallback = 'cot' if (available is None or 'cot' in available) else names[0]
        return [(fallback, 1.0)], {fallback: 1.0}, info

    greeting_idx = names.index('greeting') if 'greeting' in names else None
    if greeting_idx is not None:
        prefix, remainder = split_greeting_prefix(text)
        if (prefix is not None and remainder and has_alphanumeric(remainder)
                and not is_pure_greeting_remainder(remainder)):
            best = None
            if is_generic_content_question(remainder):
                for candidate in ('knowledge', 'cot'):
                    if (candidate in names
                            and (available is None or candidate in available)):
                        best = names.index(candidate)
                        break
            else:
                remainder_probs = _predict_probs(
                    model, tokenizer, remainder, n_classes)
                if remainder_probs is not None:
                    candidates = [
                        i for i in range(n_classes)
                        if i != greeting_idx
                        and (available is None or names[i] in available)
                    ]
                    if candidates:
                        candidate = max(
                            candidates,
                            key=lambda i: float(remainder_probs[i]))
                        best_prob = float(remainder_probs[candidate])
                        if (best_prob >= MIN_REMAINDER_TOP_PROB
                                and best_prob > float(
                                    remainder_probs[greeting_idx])):
                            best = candidate
            if best is not None:
                probs = np.zeros(n_classes, dtype=np.float64)
                probs[greeting_idx] = GREETING_BLEND_WEIGHT
                probs[best] = 1.0 - GREETING_BLEND_WEIGHT
                info['fallback'] = 'greeting_prefix'
                info['remainder'] = remainder
                info['remainder_expert'] = names[best]

    selected = select_experts(probs, names, available=available)
    order = probs.argsort()[::-1]
    top = {names[int(i)]: float(probs[int(i)]) for i in order[:3]}
    return selected, top, info


def route_message(model, tokenizer, message, expert_names=None, available=None):
    """Use the router model to select experts. Returns ``[(name, weight), ...]``."""
    selected, _, _ = route_message_details(
        model, tokenizer, message, expert_names=expert_names,
        available=available)
    return selected
