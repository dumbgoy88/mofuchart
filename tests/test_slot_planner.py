from types import SimpleNamespace

import numpy as np
import pytest

from mofuchart.analysis.models import Section, Syllable, TimingMap
from mofuchart.difficulty import DIFFICULTIES, peak_count
from mofuchart.export.heartbeat import chart_data
from mofuchart.generate import generate_charts, tune_beta
from mofuchart.generate.planner import SlotPlanner, TemplatePlan, audio_grid, blend_repeats, load_model
from mofuchart.generate.slot_features import CELL, FEATURE_NAMES, NO_SYLLABLES, design, feature_columns, grid_from_beats
from mofuchart.profiles import PROFILES
from mofuchart.validate import Validation, inspect_chart

from test_motifs_and_grids import synthetic


def measurements():
    return SimpleNamespace(
        syllables=[Syllable(.5, .8, word_start=True, stressed=True, sustain=.75)],
        stem_onsets={"drums": [[.5, .5]], "other": [[.5, .8]]}, onsets=[],
        vocal_activity=[.8] * 200, feature_step=.01, silence=[[1., 1.5]],
    )


def test_prototype_slot_features():
    grid = grid_from_beats([0., .5, 1., 1.5, 2.])
    features = feature_columns(grid, measurements(), {"drums": [1.] * 20 + [4.] * 20})
    matrix = design(features)
    at = dict(zip(FEATURE_NAMES, matrix[12], strict=True))
    assert features["silent"].sum() == 12
    assert at["beat:syl"] == at["beat:syl_ws"] == at["beat:syl_st"] == 1.
    assert at["beat:syl_sus"] == .375
    assert at["beat:drum_melody"] == 1.
    assert at["syl_dens"] == pytest.approx(1 / 49)
    assert at["phrase_start"] == 1.
    assert at["lv_drums"] == .25
    assert matrix[0, FEATURE_NAMES.index("down")] == matrix[24, FEATURE_NAMES.index("down")] == 1.
    assert all("syl" not in FEATURE_NAMES[index] and "phrase_start" not in FEATURE_NAMES[index]
               for index in NO_SYLLABLES)


def test_grid_phase_and_tempo_boundary():
    timing = TimingMap(120, [-.25, .25, .75, 1.15, 1.55], [.25], [], 4, 1.)
    grid = audio_grid(timing)
    assert grid.times[24] == .25
    assert grid.periods[36] == pytest.approx(.4)
    assert grid.times[42] == pytest.approx(.95)
    assert len(grid.times) % CELL == 0


def test_template_dp_trades_off_both_sides_of_join():
    times = np.arange(2 * CELL) * 20
    scores = np.full(len(times), -10.)
    scores[[0, 23, 24, 47]] = [1., 4., 5., 1.]
    plan = TemplatePlan(times, scores, np.ones(len(scores), dtype=bool), ((), (0,), (23,)), 80, [])
    assert plan.choose(0).tolist() == [0, 24]
    assert plan.choose(-6).size == 0


def test_template_repick_enforces_windows_spanning_multiple_cells():
    times = np.arange(5 * CELL) * 8
    scores = np.linspace(2, 3, len(times))
    picks = TemplatePlan(times, scores, np.ones(len(times), dtype=bool),
                         ((), (0,), (0, 6, 12, 18)), 30, [(500, 4), (1000, 6)]).choose(0)
    assert 0 < len(picks) <= 6
    assert peak_count(times[picks], 500) <= 4
    assert peak_count(times[picks], 1000) <= 6
    assert np.min(np.diff(times[picks])) >= 30


def test_long_rest_repick_requires_support_throughout_the_gap():
    times = np.arange(6 * CELL) * 25
    scores = np.full(len(times), -2.)
    scores[[0, 120]] = 3.
    support = np.zeros(len(times), dtype=bool)
    support[[24, 48, 72, 96]] = True
    args = times, scores, np.ones(len(times), dtype=bool), ((), (0,)), 100, [(500, 2)]
    assert TemplatePlan(*args, support=support, active_gap=2300).choose(0).tolist() == [0, 48, 120]
    support[48:96] = False
    assert TemplatePlan(*args, support=support, active_gap=2300).choose(0).tolist() == [0, 120]


def test_repeated_sections_blend_only_aligned_slots():
    original = np.array([0., 2., 4., 6., 10.])
    mixed = blend_repeats(original, [np.array([0, 2]), np.array([1, 4])])
    assert mixed.tolist() == [1., 4., 3., 6., 8.]
    assert original.tolist() == [0., 2., 4., 6., 10.]


def test_beta_uses_measured_stars_and_preserves_sparse_setting():
    attempted = []

    def arrange(beta):
        attempted.append(beta)
        return beta, 2 + int(max(0, beta))

    selection, result = tune_beta(arrange, float, 4.9, 5.1, 1.)
    assert 3 <= selection < 4
    assert result == 5
    attempted.clear()
    tune_beta(arrange, float, 4.9, 5.1, .5)
    assert attempted == [-1.5]


def test_bundled_model_schema_and_parameters():
    tiers = load_model()
    assert tuple(tiers) == tuple(DIFFICULTIES)
    for tier in tiers.values():
        assert tier.full.shape == (len(FEATURE_NAMES),)
        assert tier.no_syllables.shape == (len(NO_SYLLABLES),)
        assert () in tier.patterns
        assert len(tier.patterns) > 8


def test_slot_planner_no_syllables_and_empty_audio_grid():
    analysis = measurements()
    analysis.syllables = None
    analysis.duration = .1
    analysis.timing = TimingMap(120, [0.], [0.], [], 4, 0.)
    analysis.sections = []
    planner = SlotPlanner(analysis, {})
    assert planner.prepare("easy", [], "auto").choose(0).size == 0


def test_no_syllable_slot_ladder_reaches_the_native_validator():
    attacks = np.arange(.5, 16., .25).tolist()
    analysis = synthetic(16., attacks, [Section(0., 16., "verse", 0, .5)], vocal=False)
    profile = PROFILES["balanced"]
    charts = generate_charts(analysis, list(DIFFICULTIES), profile, 11, planner="slots")
    assert charts == generate_charts(analysis, list(DIFFICULTIES), profile, 11, planner="slots")
    for tier, events in charts.items():
        assert events
        assert all(event.source in {"other", "mix", "pulse"} for event in events)
        validation = Validation()
        inspect_chart(chart_data(events), analysis.duration, tier, validation)
        assert validation.valid, validation.errors
