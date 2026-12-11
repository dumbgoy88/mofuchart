"""Optional local transcription, supplied lyric alignment, and vocal timing cache."""

import hashlib
import os
import re
import sys
import unicodedata
from bisect import bisect_left
from dataclasses import asdict, replace
from difflib import SequenceMatcher
from functools import cache
from importlib.util import find_spec
from itertools import groupby
from math import gcd
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from mofuchart.audio import SAMPLE_RATE

from . import VERSION, cache_directory, read_json, write_json
from .models import Analysis, Syllable, VocalWord
from . import alignment
from .syllables import (acoustic_syllables, measure, syllables_from_alignment, syllables_from_words,
                        with_sustains)

SYLLABLE_VERSION = "v14"
JAPANESE = re.compile(r"[ぁ-ゖァ-ヺー一-龯々]")
KANA = re.compile(r"[ぁ-ゖァ-ヺー]")
SMALL_KANA = "ゃゅょぁぃぅぇぉゎャュョァィゥェォヮ"
WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
CACHED_MODELS = {
    "large-v3": "Systran/faster-whisper-large-v3",
    "turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
    "medium": "Systran/faster-whisper-medium",
    "small": "Systran/faster-whisper-small",
    "base": "Systran/faster-whisper-base",
    "tiny": "Systran/faster-whisper-tiny",
}


def resolve_model(requested: str | None) -> str | None:
    if find_spec("faster_whisper") is None:
        return None
    from huggingface_hub import try_to_load_from_cache

    if requested is not None:
        local = Path(requested).expanduser()
        if local.is_dir():
            return str(local.resolve())
        return requested
    for name, repo in CACHED_MODELS.items():
        if isinstance(try_to_load_from_cache(repo, "model.bin"), str):
            return name
    return "small"


def transcribe(samples, model: str, language: str | None, lyrics: str) -> tuple[str, list[VocalWord]]:
    from faster_whisper import WhisperModel

    rate = 16000
    divisor = gcd(rate, SAMPLE_RATE)
    if SAMPLE_RATE != rate:
        samples = resample_poly(samples, rate // divisor, SAMPLE_RATE // divisor)
    samples = np.asarray(samples, dtype=np.float32)
    threads = min(8, len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1))
    engine = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=threads)
    segments, info = engine.transcribe(
        samples, language=language, word_timestamps=True, vad_filter=False,
        condition_on_previous_text=False, language_detection_segments=3,
        initial_prompt="\n".join(lyric_lines(lyrics))[:480] or None,
    )
    words = []
    for line, segment in enumerate(segments):
        for word in segment.words or ():
            text = word.word.strip()
            if WORD.search(text) and 0 <= word.start <= word.end <= len(samples) / rate + .05:
                words.append(VocalWord(text, word.start, word.end, line, word.probability))
    return info.language, words


def lyric_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines()
            if WORD.search(line) and not re.fullmatch(r"\s*\[.*\]\s*", line)]


def surface_tokens(text: str) -> list[str]:
    return WORD.findall(unicodedata.normalize("NFKC", text).replace("’", "'"))


def normalized(text: str) -> str:
    return "".join(surface_tokens(text)).casefold()


@cache
def english_dictionary():
    import cmudict
    import pyphen

    return cmudict.dict(), pyphen.Pyphen(lang="en_US")


@cache
def japanese_dictionary():
    from pykakasi import kakasi

    return kakasi()


def word_reading(text: str, language: str) -> list[tuple[str, bool]]:
    surface = normalized(text)
    if not surface:
        return []
    if JAPANESE.search(surface):
        if find_spec("pykakasi") is not None:
            surface = "".join(part["hira"] for part in japanese_dictionary().convert(surface))
        kana = KANA.findall(surface)
        mora = []
        for character in kana:
            if mora and character in SMALL_KANA:
                mora[-1] += character
            else:
                mora.append(character)
        return [(part, False) for part in mora] or [(text, False)]
    groups = list(re.finditer(r"[aeiouy]+", surface))
    if language == "en" and len(groups) > 1 and surface.endswith("e"):
        if not re.search(r"[^aeiou]le$", surface):
            groups.pop()
    if language == "en" and find_spec("cmudict") is not None:
        dictionary, hyphenator = english_dictionary()
        entries = dictionary.get(surface, ())
        if entries:
            stress = [part[-1] != "0" for part in entries[0] if part[-1].isdigit()]
            if stress:
                parts = hyphenator.inserted(surface).split("-")
                if len(parts) != len(stress):
                    parts = split_reading(surface, groups, len(stress))
                return list(zip(parts, stress, strict=True))
    return [(part, index == 0) for index, part in enumerate(split_reading(surface, groups, max(1, len(groups))))]


def split_reading(surface: str, groups, count: int) -> list[str]:
    if count <= 1:
        return [surface]
    cuts = [max(left.end(), right.start() - 1) for left, right in zip(groups, groups[1:count])]
    if len(cuts) != count - 1:
        # Pronunciation can contain more nuclei than spelling (e.g. a
        # contraction). Keep display fragments distinct from the word itself.
        return [surface] + ["·"] * (count - 1)
    starts = [0, *cuts, len(surface)]
    return [surface[a:b] for a, b in zip(starts, starts[1:])]


def japanese_words(words: list[VocalWord]) -> list[VocalWord]:
    """Reassemble compounds split by Whisper before looking up their readings."""
    result = []
    for (_, is_japanese), group in groupby(words, key=lambda word: (word.line, bool(JAPANESE.search(word.text)))):
        parts = list(group)
        if not is_japanese:
            result.extend(parts)
            continue
        text = []
        spans = []
        for word in parts:
            token = "".join(surface_tokens(word.text))
            if not token:
                continue
            step = (word.end - word.start) / len(token)
            for i, character in enumerate(token):
                text.append(character)
                spans.append((word.start + i * step, word.start + (i + 1) * step, word.confidence))
        joined = "".join(text)
        tokens = [part["orig"] for part in japanese_dictionary().convert(joined)]
        if "".join(tokens) != joined:
            result.extend(parts)
            continue
        start = 0
        for token in tokens:
            end = start + len(token)
            result.append(VocalWord(token, spans[start][0], spans[end - 1][1], parts[0].line,
                                    float(np.mean([p[2] for p in spans[start:end]]))))
            start = end
    return result


def lyric_alignment(words: list[VocalWord], lyrics: str, language: str) -> list[VocalWord]:
    """Use matching words as timing anchors and repair short gaps between them."""
    tokens = []
    for line, text in enumerate(lyric_lines(lyrics)):
        if language == "ja" and JAPANESE.search(text) and find_spec("pykakasi") is not None:
            pieces = [token for part in japanese_dictionary().convert(text) for token in surface_tokens(part["orig"])]
        else:
            pieces = surface_tokens(text)
        tokens.extend((token, line) for token in pieces)
    if not tokens or not words:
        return words
    matcher = SequenceMatcher(None, [normalized(word.text) for word in words],
                              [normalized(token) for token, _ in tokens], autojunk=False)
    if matcher.ratio() < .33:
        return words
    result = []
    for operation, a, b, x, y in matcher.get_opcodes():
        if operation == "equal" or (operation == "replace" and b - a == y - x <= 5):
            result.extend(replace(words[i], text=tokens[j][0], line=tokens[j][1])
                          for i, j in zip(range(a, b), range(x, y)))
            continue
        # Only interpolate a small passage bracketed by reliable text matches.
        # This keeps omitted repeats, ad-libs and wrong lyric files from
        # attributing an entire instrumental break to text.
        preceded = a > 0 and x > 0
        followed = b < len(words) and y < len(tokens)
        line = tokens[min(x, len(tokens) - 1)][1]
        if not ((preceded or followed) and y - x <= 8):
            result.extend(replace(word, line=line) for word in words[a:b])
            continue
        if y == x or (a == b and not (preceded and followed)):
            continue
        start = words[a].start if a < b else words[a - 1].end
        end = words[b - 1].end + .06 if a < b else words[b].start
        if b < len(words):
            end = min(words[b].start, end)
        readings = [max(1, len(word_reading(token, language))) for token, _ in tokens[x:y]]
        total = sum(readings)
        if not .050 * total <= end - start <= min(4., .60 * total):
            result.extend(replace(word, line=line) for word in words[a:b])
            continue
        elapsed = start
        for (token, line), count in zip(tokens[x:y], readings, strict=True):
            stop = elapsed + (end - start) * count / total
            result.append(VocalWord(token, elapsed, stop, line, .55))
            elapsed = stop
    return result


def fill_transcript_gaps(novelty, words: list[VocalWord], syllables: list[Syllable]) -> list[Syllable]:
    """Recover strong acoustic events in long passages omitted by ASR."""
    gaps = []
    previous = 0.
    for word in words:
        if word.start - previous >= 1.4:
            gaps.append((previous + .19, word.start - .19))
        previous = max(previous, word.end)
    end = len(novelty.score) * novelty.step
    if end - previous >= 1.4:
        gaps.append((previous + .19, end))
    if not gaps:
        return syllables
    ends = [stop for _, stop in gaps]
    for part in acoustic_syllables(novelty):
        i = bisect_left(ends, part.time)
        if i < len(gaps) and gaps[i][0] <= part.time and part.confidence >= .51:
            syllables.append(part)
    return with_sustains(sorted(syllables, key=lambda part: part.time), novelty)


def syllable_cache_key(model: str | None, language: str | None, lyrics: str) -> str:
    return hashlib.sha256("\0".join((model or "acoustic", language or "", lyrics)).encode()).hexdigest()


def add_syllables(analysis: Analysis, get_voice, cached: bool, lyrics: str,
                  requested: str | None, language: str | None) -> Analysis:
    if not analysis.vocal_stem_activity:
        raise ValueError("Vocal note sourcing requires a usable Demucs vocal stem.")
    model = resolve_model(requested)
    key = syllable_cache_key(model, language, lyrics)
    path = cache_directory() / f"{SYLLABLE_VERSION}-syllables-{analysis.audio_hash}-{key}.json"
    if cached and (data := read_json(path)) is not None:
        try:
            return replace(analysis, vocal_words=[VocalWord(**word) for word in data["vocal_words"]],
                           syllables=[Syllable(**part) for part in data["syllables"]],
                           vocal_timing=data["vocal_timing"], vocal_language=data["vocal_language"])
        except (KeyError, TypeError, ValueError):
            pass
    samples = get_voice()
    novelty = measure(samples, SAMPLE_RATE, analysis.pitch, analysis.feature_step)
    words = []
    forced = {}
    detected = None
    failed = False
    if model is not None and novelty.active.any():
        raw_cache = cache_directory() / f"{VERSION}-asr-{analysis.audio_hash}-{key}.json"
        try:
            raw = read_json(raw_cache) if cached else None
            if raw is not None:
                try:
                    detected = raw["language"]
                    words = [VocalWord(**word) for word in raw["words"]]
                except (KeyError, TypeError, ValueError):
                    raw = None
            if raw is None:
                detected, words = transcribe(samples, model, language, lyrics)
                if cached:
                    write_json(raw_cache, {"language": detected, "words": [asdict(word) for word in words]})
        except Exception as exc:
            if requested is not None or language is not None:
                raise ValueError(f"Could not transcribe vocals ({exc})") from exc
            print(f"Vocal transcription unavailable ({exc}). Estimating syllables acoustically.", file=sys.stderr)
            failed = True
    if lyrics and not words:
        print("Vocal transcription is unavailable for the supplied lyrics. Estimating syllables acoustically.",
              file=sys.stderr)
    if words and detected == "ja" and find_spec("pykakasi") is not None:
        words = japanese_words(words)
    if words and lyrics:
        aligned = lyric_alignment(words, lyrics, detected)
        if aligned is words:
            print("Could not align the supplied lyrics reliably. Using the recognized words.", file=sys.stderr)
        words = aligned
    if words:
        readings = [word_reading(word.text, detected) for word in words]
        syllables = syllables_from_words(novelty, words, readings)
        forced = alignment.align(samples, SAMPLE_RATE, words, [[text for text, _ in reading] for reading in readings])
        if forced:
            syllables = syllables_from_alignment(novelty, words, readings, forced, syllables)
        if syllables:
            syllables = fill_transcript_gaps(novelty, words, syllables)
    else:
        syllables = acoustic_syllables(novelty)
    if words and not syllables:
        words = []
        syllables = acoustic_syllables(novelty)
    timing = f"Whisper ({Path(model).name}) + acoustics" if words else "acoustic"
    if words and forced:
        timing = f"Whisper ({Path(model).name}) + forced alignment ({len(forced)}/{len(words)} words)"
    if cached and not failed:
        write_json(path, {"vocal_words": [asdict(word) for word in words],
                          "syllables": [asdict(part) for part in syllables],
                          "vocal_timing": timing, "vocal_language": detected})
    return replace(analysis, vocal_words=words, syllables=syllables, vocal_timing=timing, vocal_language=detected)
