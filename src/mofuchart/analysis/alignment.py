"""Character-level forced alignment of the sung words against the vocal stem.

Whisper word timestamps drift by a syllable or more on fast lines, which
fits syllables to the neighboring attack. A CTC aligner (torchaudio's MMS
aligner, a multilingual wav2vec2 model) places each character of the known
text within 20 ms frames. Words come from the transcript in the order they
were sung, so lyric files with omitted repeats cannot misplace a line.
"""

import re
import sys
import unicodedata
from dataclasses import dataclass
from functools import cache
from importlib.util import find_spec
from math import gcd

import numpy as np
from scipy.signal import resample_poly

from .models import VocalWord

RATE = 16000
CHUNK = 30.
CONTEXT = 1.
GROUP_GAP = 1.2
GROUP_LENGTH = 16.
MARGIN = .5
JAPANESE = re.compile(r"[ぁ-ゖァ-ヺー一-龯々]")


@dataclass(frozen=True)
class AlignedWord:
    index: int
    parts: list[float]  # Onset of each reading part, in seconds.
    score: float


def available() -> bool:
    return find_spec("torchaudio") is not None and find_spec("torch") is not None


@cache
def aligner():
    import torch
    import torchaudio

    bundle = torchaudio.pipelines.MMS_FA
    model = bundle.get_model(with_star=True).eval()
    labels = bundle.get_labels(star="*")
    return model, {label: i for i, label in enumerate(labels)}, torch


def romanize(text: str) -> str:
    if JAPANESE.search(text) and find_spec("pykakasi") is not None:
        from pykakasi import kakasi

        text = "".join(part["hepburn"] for part in kakasi().convert(text))
    text = unicodedata.normalize("NFKD", text).casefold().replace("’", "'")
    return re.sub(r"[^a-z']", "", text).strip("'")


def emissions(samples, sample_rate):
    """Frame log-probabilities, computed in overlapping windows to bound memory."""
    model, _, torch = aligner()
    divisor = gcd(RATE, sample_rate)
    audio = resample_poly(samples, RATE // divisor, sample_rate // divisor).astype(np.float32)
    frames = []
    hop = round(CHUNK * RATE)
    context = round(CONTEXT * RATE)
    with torch.inference_mode():
        for start in range(0, len(audio), hop):
            lo = max(0, start - context)
            window = torch.from_numpy(audio[lo:start + hop + context])[None]
            if window.shape[1] < 400:
                break
            out = torch.log_softmax(model(window)[0][0], -1)
            per_sample = out.shape[0] / window.shape[1]
            first = round((start - lo) * per_sample)
            last = first + round(min(hop, len(audio) - start) * per_sample)
            frames.append(out[first:last])
    log_probs = torch.cat(frames)
    return log_probs, len(audio) / RATE / max(1, log_probs.shape[0])


def word_groups(words: list[VocalWord]) -> list[list[int]]:
    groups = []
    for i, word in enumerate(words):
        if (groups and word.start - words[groups[-1][-1]].end < GROUP_GAP
                and word.end - words[groups[-1][0]].start < GROUP_LENGTH):
            groups[-1].append(i)
        else:
            groups.append([i])
    return groups


def align(samples, sample_rate, words: list[VocalWord],
          part_texts: list[list[str]]) -> dict[int, AlignedWord]:
    """Return part onsets for each word that aligned with confidence."""
    if not words or len(samples) < sample_rate // 4 or not available():
        return {}
    try:
        log_probs, frame = emissions(samples, sample_rate)
    except Exception as exc:  # Model download or runtime failure: keep ASR timing.
        print(f"Forced alignment unavailable ({exc}). Using ASR word timing.", file=sys.stderr)
        return {}
    _, index, torch = aligner()
    import torchaudio.functional as F

    star = index["*"]
    result = {}
    for group in word_groups(words):
        lo = max(0, int((words[group[0]].start - MARGIN) / frame))
        hi = min(log_probs.shape[0], int(np.ceil((words[group[-1]].end + MARGIN) / frame)))
        tokens, owners = [star], [None]
        for i in group:
            for p, part in enumerate(part_texts[i]):
                for character in romanize(part):
                    if character in index:
                        tokens.append(index[character])
                        owners.append((i, p))
            tokens.append(star)
            owners.append(None)
        repeats = sum(a == b for a, b in zip(tokens, tokens[1:]))
        if len(tokens) == len(group) + 1 or hi - lo < len(tokens) + repeats:
            continue
        path, scores = F.forced_align(log_probs[None, lo:hi], torch.tensor([tokens], dtype=torch.int32), blank=0)
        spans = F.merge_tokens(path[0], scores[0].exp())
        if len(spans) != len(tokens):
            continue
        onsets: dict[int, dict[int, float]] = {}
        word_scores: dict[int, list[float]] = {}
        for owner, span in zip(owners, spans):
            if owner is None:
                continue
            i, p = owner
            onsets.setdefault(i, {}).setdefault(p, (lo + span.start) * frame)
            word_scores.setdefault(i, []).append(float(span.score))
        for i in group:
            if i not in onsets:
                continue
            # Sung, processed vowels score low even when aligned well, so
            # the score is a confidence weight rather than a gate.
            score = float(np.mean(word_scores[i]))
            count = len(part_texts[i])
            known = onsets[i]
            if 0 not in known:
                continue
            end = words[i].end
            parts = []
            for p in range(count):
                if p in known:
                    parts.append(known[p])
                    continue
                # A part with no alignable letters: share the gap evenly.
                following = next((known[q] for q in range(p + 1, count) if q in known), max(end, parts[-1] + .06))
                parts.append(parts[-1] + (following - parts[-1]) / 2)
            result[i] = AlignedWord(i, parts, score)
    return result
