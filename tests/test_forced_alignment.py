import numpy as np

from mofuchart.analysis import alignment
from mofuchart.analysis.models import VocalWord
from mofuchart.analysis.syllables import Novelty, syllables_from_alignment


def novelty_with_peaks(times, length=3., step=.006):
    score = np.zeros(round(length / step))
    for time in times:
        score[round(time / step)] = 1.
    active = np.ones(len(score), dtype=bool)
    return Novelty(step, score, score, active, active)


def test_romanize_keeps_aligner_letters():
    assert alignment.romanize("Don’t") == "don't"
    assert alignment.romanize("lil'") == "lil"
    assert alignment.romanize("Café!") == "cafe"


def test_word_groups_split_at_rests_and_length():
    words = [VocalWord("a", 0, .2, 0), VocalWord("b", .3, .5, 0), VocalWord("c", 3., 3.2, 1)]
    assert alignment.word_groups(words) == [[0, 1], [2]]


def test_aligned_onsets_move_to_the_nearby_attack_and_keep_order():
    words = [VocalWord("get", .9, 1.1, 0), VocalWord("it", 1.1, 1.3, 0), VocalWord("go", 1.4, 1.6, 0)]
    readings = [[("get", True)], [("it", True)], [("go", True)]]
    # Letters arrive a frame late (vowel-initial "it" by 40 ms).
    aligned = {0: alignment.AlignedWord(0, [1.02], .3), 1: alignment.AlignedWord(1, [1.24], .3)}
    from mofuchart.analysis.models import Syllable

    fallback = [Syllable(1.5, .5, 2, "go", True, True)]
    result = syllables_from_alignment(novelty_with_peaks([1.0, 1.2, 1.5]), words, readings, aligned, fallback)
    assert [round(part.time, 2) for part in result] == [1.0, 1.2, 1.5]
    assert [part.text for part in result] == ["get", "it", "go"]


def test_alignment_never_jumps_to_the_previous_syllable_attack():
    words = [VocalWord("bark", .9, 1.2, 0)]
    readings = [[("bark", True)]]
    aligned = {0: alignment.AlignedWord(0, [1.10], .3)}
    # The only attack is 100 ms early, beyond the allowed lead.
    result = syllables_from_alignment(novelty_with_peaks([1.0]), words, readings, aligned, [])
    assert [round(part.time, 2) for part in result] == [1.1]
