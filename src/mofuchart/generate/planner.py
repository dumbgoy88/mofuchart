"""Select playable two-beat cells from learned slot log-odds."""

import json
from collections import defaultdict
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

import numpy as np

from mofuchart.difficulty import DIFFICULTIES
from mofuchart.priors import PRIORS

from .models import Event
from .slot_features import (CELL, FEATURE_NAMES, NO_SYLLABLES, STEMS, TICKS, design, feature_columns,
                            grid_from_beats, syllable_times)

PLANNERS = ("legacy", "slots")
DEFAULT_PLANNER = "legacy"
VOCAL_BONUS = 1.4
# Vocal-led charts: the official-trained model prefers beats with kick/808
# support, so on a fast rap over a heavy 808 the "vocals" bonus alone still
# charted the drums (playtest, doggirl anthem Hard). While a line is sung,
# only slots carrying a syllable may hold a note (on Hard and below, a 16th
# syllable may collapse onto its 8th). Between lines, follow the melody stem
# and discourage kick/808-only slots.
SUNG_REACH = 9  # ticks (3/4 beat) around a syllable that count as a sung line
WORD_START_BONUS = .6
MELODY_BONUS, LOW_END_PENALTY = 1.0, 1.2
RUN_BONUS = 2.
# Let density gather inside a sung phrase (runs, then breaths): vocal-led
# quotas smooth over five two-beat cells instead of three.
PHRASE_QUOTA_CELLS = 5
NESTING_BONUS = (0., .35, 1.30, .75, .85)
MAX_LOG_ODDS = np.log(9999.)
ACTIVE_GAP_MS = (3100, 2700, 2300, 2200, 2200)
# A global log-odds threshold thins a song by deleting its weakest slots
# first. When the star window cuts the model's expected count (a 188 BPM
# remix: about 730 expected Hard notes, 420-490 allowed), whole passages of
# moderately likely slots (a busy instrumental drop) vanish while sung lines
# keep every strong slot: "waiting, then a spasm of notes". Instead, each
# cell gets a quota of scale x its expected count (smoothed over three cells),
# and the star loop tunes the scale. Slot log-odds still choose positions.
# Official-song holdout at the official count (weight, power): (0.7, 1.5) keeps
# pauses/min at official levels (Hard 6.0 vs 6.1) for about -2 F1 points vs a
# global threshold. Power > 1 restores some of the contrast that the smooth
# expectation lacks, so real rests survive.
QUOTA_WEIGHT = .7
QUOTA_POWER = 1.5
# Tap guides: the target tier and above keep every tap; lower tiers prefer
# taps and thin them with the usual per-cell quotas.
TAP_FORCE = 25.
TAP_BONUS = 1.
MAX_TAP_SUBSET = 10


@dataclass(frozen=True)
class TierModel:
    full: np.ndarray
    no_syllables: np.ndarray
    patterns: tuple[tuple[int, ...], ...]
    lower_retention: float


@cache
def load_model():
    data = json.loads(files("mofuchart").joinpath("models", "slot_model.json").read_text(encoding="utf-8"))
    if (data["version"] != 2 or tuple(data["feature_names"]) != FEATURE_NAMES
            or data["no_syllables_features"] != [FEATURE_NAMES[i] for i in NO_SYLLABLES]):
        raise ValueError("The bundled slot model has an incompatible feature schema")
    tiers = {}
    for name in DIFFICULTIES:
        tier = data["tiers"][name]
        full = np.asarray(tier["coefficients"]["full"])
        reduced = np.asarray(tier["coefficients"]["no_syllables"])
        patterns = tuple(tuple(template["slots"]) for template in tier["templates"])
        if (full.shape != (len(FEATURE_NAMES),) or reduced.shape != (len(NO_SYLLABLES),)
                or not np.isfinite(full).all() or not np.isfinite(reduced).all() or () not in patterns
                or any(pattern != tuple(sorted(set(pattern))) or any(not 0 <= tick < CELL for tick in pattern)
                       for pattern in patterns)):
            raise ValueError(f"The bundled slot model has invalid parameters for {name}")
        tiers[name] = TierModel(full, reduced, patterns, data["official_nesting_train"].get(name, 0.))
    return tiers


def audio_grid(timing):
    beats = np.asarray(timing.beats)
    if len(beats) < 2:
        return grid_from_beats(beats)
    downbeat = timing.downbeats[0] if timing.downbeats else beats[0]
    if downbeat < beats[0]:
        origin = round((downbeat - beats[0]) / (beats[1] - beats[0]))
    else:
        origin = int(np.argmin(abs(beats - downbeat)))
    # Pad with unusable slots so partial opening and closing cells retain phase.
    first_beat = 0
    if origin % 2:
        beats = np.r_[2 * beats[0] - beats[1], beats]
        first_beat = -1
    if len(beats) % 2 == 0:
        beats = np.r_[beats, 2 * beats[-1] - beats[-2]]
    return grid_from_beats(beats, first_beat=first_beat)


# Vocal-led charts put a note on every sung syllable (playtest: "every
# syllable of every vocal should be a note"). Each syllable is quantized to
# the 16th grid, as an official charter would: a singer's natural timing
# scatters about 25 ms around the grid, and charting the raw attacks sounds
# off the beat (doggirl playtest). Each tier is limited only by its minimum
# gap, converted to ticks.
SYLLABLE_FORCE = 25.
VOCAL_LATTICE = (0, 3, 6, 9)
QUANTIZE_LIMIT = .065


@cache
def vocal_patterns(spacing, lattice=VOCAL_LATTICE):
    ticks = [tick for tick in range(CELL) if tick % TICKS in lattice]
    found = []

    def extend(pattern, start):
        found.append(tuple(pattern))
        for i in range(start, len(ticks)):
            if not pattern or ticks[i] - pattern[-1] >= spacing:
                extend(pattern + [ticks[i]], i + 1)
    extend([], 0)
    return tuple(found)


def quantize_syllables(times, syllables, lattice=VOCAL_LATTICE, limit=QUANTIZE_LIMIT):
    """Give each syllable its own grid slot, in sung order.

    A syllable whose nearest slot is taken moves to the next free slot if it
    stays within `limit`; otherwise it is dropped (two syllables cannot share
    one note).
    """
    candidates = np.flatnonzero(np.isin(np.arange(len(times)) % CELL % TICKS, lattice))
    slots = np.full(len(syllables), -1)
    if not len(candidates):
        return slots
    slot_times = times[candidates]
    previous = -1
    for i, time in enumerate(syllables):
        j = int(np.clip(np.searchsorted(slot_times, time), 1, len(slot_times) - 1))
        j -= abs(slot_times[j - 1] - time) <= abs(slot_times[j] - time)
        if j <= previous:
            j = previous + 1
        if j < len(slot_times) and abs(slot_times[j] - time) <= limit:
            slots[i] = candidates[j]
            previous = j
    return slots


def usable_pattern(pattern, rank):
    for start in (0, TICKS):
        ticks = {tick - start for tick in pattern if start <= tick < start + TICKS}
        triplet = bool(ticks & {4, 8})
        if triplet and not ticks <= {0, 4, 8}:
            return False
        if rank <= 1 and not ticks <= {0, 6}:
            return False
        if rank == 2 and not ticks <= {0, 4, 6, 8}:
            return False
        if not ticks <= {0, 3, 4, 6, 8, 9}:
            return False
    return True


class TemplatePlan:
    """Prepare cell scores and a minimum-gap transition mask once per tier."""

    def __init__(self, times, log_odds, allowed, patterns, gap, peaks, *, support=None, active_gap=None,
                 expected=None, quota_weight=QUOTA_WEIGHT, runs=None, quota_window=3):
        self.times = times
        self.log_odds = log_odds
        self.peaks = [(gap, 1), *peaks]
        self.active_gap = active_gap
        self.members = np.zeros((len(patterns), CELL), dtype=bool)
        self.first = np.zeros(len(patterns), dtype=int)
        self.last = np.zeros(len(patterns), dtype=int)
        for index, pattern in enumerate(patterns):
            self.members[index, list(pattern)] = True
            if pattern:
                self.first[index], self.last[index] = pattern[0], pattern[-1]
        self.counts = self.members.sum(axis=1)
        self.fill_slots = (np.flatnonzero(allowed & support & np.tile(
            self.members[self.counts == 1].any(axis=0), len(times) // CELL)) if support is not None else None)
        active = self.counts > 0
        self.feasible = (np.asarray(~allowed.reshape(-1, CELL), dtype=np.float32)
                         @ self.members.T.astype(np.float32)) == 0
        cells = times.reshape(-1, CELL)
        for index, pattern in enumerate(patterns):
            if len(pattern) >= 2:
                self.feasible[:, index] &= (np.diff(cells[:, pattern], axis=1) >= gap).all(axis=1)
        self.scores = log_odds.reshape(-1, CELL) @ self.members.T
        if runs is not None and len(self.scores):
            # Reward consecutive picks that both carry a syllable: a sung
            # fragment charted whole reads as the vocal line, while scattered
            # on-beat syllables read as the kick pattern.
            strength, spacing = runs
            lead = strength.reshape(-1, CELL)
            bonus = np.zeros_like(self.scores)
            for index, pattern in enumerate(patterns):
                for a, b in zip(pattern, pattern[1:]):
                    if b - a <= spacing:
                        bonus[:, index] += np.minimum(lead[:, a], lead[:, b])
            self.scores = self.scores + bonus
        self.quota = None
        if expected is not None and len(self.scores):
            per_cell = np.where(allowed, expected, 0.).reshape(-1, CELL).sum(axis=1)
            half = quota_window // 2
            self.quota = np.convolve(np.pad(per_cell, half, mode="edge"), np.full(quota_window, 1 / quota_window),
                                     "valid")
            mean = self.quota[self.quota > 0].mean() if (self.quota > 0).any() else 1.
            self.quota = mean * (self.quota / mean) ** QUOTA_POWER
            self.quota_weight = quota_weight
        # The transition depends only on the next first tick. Factor the mask
        # by that tick to avoid a quadratic template-by-template DP.
        self.first_bins, self.first_index = np.unique(np.where(active, self.first, CELL), return_inverse=True)
        next_time = cells[1:, np.minimum(self.first_bins, CELL - 1)]
        previous_time = cells[:-1, self.last]
        self.joins = (next_time[:, None, :] - previous_time[:, :, None] >= gap)
        self.joins[:, ~active, :] = True
        self.joins[:, :, self.first_bins == CELL] = True

    def path(self, beta, feasible):
        if not len(self.scores):
            return np.array([], dtype=int)
        if self.quota is None:
            scores = self.scores + beta * self.counts
        else:
            # beta scales every quota (as its log) and also prices each note, so
            # strongly favored slots (sung runs) still respond to the star loop.
            target = np.exp(beta) * self.quota
            scores = (self.scores + beta * self.counts
                      - self.quota_weight * (self.counts[None, :] - target[:, None]) ** 2)
        scores = np.where(feasible, scores, -np.inf)
        best = scores[0]
        back = np.empty((len(scores), len(self.first_bins)), dtype=int)
        columns = np.arange(len(self.first_bins))
        for cell, join in enumerate(self.joins, 1):
            transitions = np.where(join, best[:, None], -np.inf)
            previous = transitions.argmax(axis=0)
            back[cell] = previous
            best = scores[cell] + transitions[previous, columns][self.first_index]
        template = int(best.argmax())
        chosen = np.empty(len(scores), dtype=int)
        for cell in range(len(scores) - 1, 0, -1):
            chosen[cell] = template
            template = back[cell, self.first_index[template]]
        chosen[0] = template
        return np.flatnonzero(self.members[chosen].ravel())

    def choose(self, beta):
        feasible = self.feasible.copy()
        while True:
            chosen = self.path(beta, feasible)
            times = self.times[chosen]
            rejected = set()
            for window, limit in self.peaks:
                overlaps = np.flatnonzero(times[limit:] - times[:-limit] < window)
                # A window spanning more than two cells needs more history
                # than a pairwise transition. Ban its weakest hit and re-pick.
                for start in overlaps:
                    if any(start <= index <= start + limit for index in rejected):
                        continue
                    local = chosen[start:start + limit + 1]
                    rejected.add(start + int(self.log_odds[local].argmin()))
            if not rejected:
                return self.fill_active_gaps(chosen) if self.active_gap and len(chosen) else chosen
            for slot in chosen[sorted(rejected)]:
                cell, tick = divmod(int(slot), CELL)
                feasible[cell, self.members[:, tick]] = False

    def fill_active_gaps(self, chosen):
        """Re-pick empty internal cells when strong evidence spans a long gap."""
        from mofuchart.difficulty import peak_count

        placed = list(self.times[chosen])
        occupied = set(chosen // CELL)
        extra = []
        times = self.times[self.fill_slots]
        for a, b in zip(self.times[chosen], self.times[chosen][1:]):
            if b - a <= self.active_gap:
                continue
            inside = self.fill_slots[np.searchsorted(times, a + 250):np.searchsorted(times, b - 250)]
            thirds = np.linspace(a, b, 4)
            if not all(np.any((self.times[inside] >= left) & (self.times[inside] < right))
                       for left, right in zip(thirds, thirds[1:])):
                continue
            # Keep the hit nearest the middle of each subinterval among
            # similarly scored slots. Only single-hit templates can fill.
            pieces = int(np.ceil((b - a) / self.active_gap))
            for target in np.linspace(a, b, pieces + 1)[1:-1]:
                near = inside[abs(self.times[inside] - target) < .34 * self.active_gap]
                preference = self.log_odds[near] - abs(self.times[near] - target) / 360
                for slot in near[np.argsort(-preference, kind="stable")]:
                    cell, time = int(slot // CELL), int(self.times[slot])
                    if cell in occupied or any(
                        peak_count([t for t in placed if abs(t - time) < window] + [time], window) > limit
                        for window, limit in self.peaks
                    ):
                        continue
                    placed.append(time)
                    occupied.add(cell)
                    extra.append(slot)
                    break
        return np.sort(np.r_[chosen, np.asarray(extra, dtype=int)])


def section_positions(analysis, grid):
    times = grid.times + .003
    bars = np.asarray(analysis.timing.downbeats or [0.])
    starts = np.asarray([section.start for section in analysis.sections] or [0.])
    bar_index = np.clip(np.searchsorted(bars, times, side="right") - 1, 0, len(bars) - 1)
    section_index = np.clip(np.searchsorted(starts, times, side="right") - 1, 0, len(starts) - 1)
    section_bar = np.maximum(0, np.searchsorted(bars, starts + .003, side="right") - 1)
    clusters = [section.cluster for section in analysis.sections] or [0]
    phase = np.rint((grid.times - bars[bar_index]) / grid.periods * TICKS).astype(int)
    # Phase comes from beat indices through tempo changes.
    beat_times = grid.times[::TICKS]
    if len(beat_times):
        right = np.minimum(np.searchsorted(beat_times, bars), len(beat_times) - 1)
        left = np.maximum(0, right - 1)
        nearest = np.where(abs(beat_times[left] - bars) < abs(beat_times[right] - bars), left, right)
        bar_beats = grid.beats[TICKS * nearest] + np.rint(
            (bars - beat_times[nearest]) / grid.periods[TICKS * nearest])
        phase = np.rint((grid.beats - bar_beats[bar_index]) * TICKS).astype(int)
    return section_index, np.asarray(clusters)[section_index], bar_index - section_bar[section_index], phase, bars[bar_index]


def blend_repeats(log_odds, groups, amount=.5):
    mixed = log_odds.copy()
    for slots in groups:
        mixed[slots] = (1 - amount) * log_odds[slots] + amount * log_odds[slots].mean()
    return mixed


def nearest_attack(times, attacks):
    if not len(attacks):
        return np.full(len(times), -1), np.full(len(times), np.inf)
    order = np.argsort(attacks, kind="stable")
    attacks = np.asarray(attacks)[order]
    indices = np.searchsorted(attacks, times)
    right = np.minimum(indices, len(attacks) - 1)
    left = np.maximum(0, indices - 1)
    nearest = np.where(abs(attacks[left] - times) <= abs(attacks[right] - times), left, right)
    return order[nearest], abs(attacks[nearest] - times)


def tap_patterns(tapped, covered):
    """Every subset of each covered cell's tapped ticks, so lower tiers can thin."""
    found = set()
    for cell, (taps, inside) in enumerate(zip(tapped.reshape(-1, CELL), covered.reshape(-1, CELL))):
        if not inside.any():
            continue
        ticks = tuple(int(tick) for tick in np.flatnonzero(taps))
        if len(ticks) > MAX_TAP_SUBSET:
            # Very dense cells: keep the full take and every one-note omission.
            found.add(ticks)
            found.update(ticks[:i] + ticks[i + 1:] for i in range(len(ticks)))
            continue
        for mask in range(1 << len(ticks)):
            found.add(tuple(tick for i, tick in enumerate(ticks) if mask >> i & 1))
    return found


class SlotPlanner:
    def __init__(self, analysis, levels, guide=None):
        self.analysis = analysis
        self.guide = guide if guide is not None and guide.taps else None
        self.grid = audio_grid(analysis.timing)
        self.features = feature_columns(self.grid, analysis, levels)
        self.design = design(self.features)
        self.times = np.rint(self.grid.times * 1000).astype(int)
        self.positions = section_positions(analysis, self.grid)
        sections, clusters, bars, phases, _ = self.positions
        self.allowed = ((self.grid.times >= .04) & (self.grid.times < analysis.duration - .035)
                        & ~self.features["silent"].astype(bool))
        groups = defaultdict(list)
        for index in np.flatnonzero(self.allowed & (phases >= 0)):
            groups[clusters[index], bars[index], phases[index]].append(index)
        self.repeats = [np.array(group) for group in groups.values() if len(set(sections[group])) > 1]
        self.models = load_model()
        self.base_scores = {}
        f = self.features
        self.support = ((f["syl"] >= .55) | ((f["on_drums"] >= .55)
                        & (np.maximum(f["on_bass"], f["on_other"]) >= .40)
                        & (f["lv_drums"] + f["lv_other"] + f["lv_bass"] >= 2.)))
        self.support &= np.isin(self.grid.ticks % TICKS, (0, 6))
        self.syllable_times = syllable_times(analysis)
        self.syllable_slots = quantize_syllables(self.grid.times, self.syllable_times)
        self.syllable_ticks = np.zeros(len(self.grid.times))
        self.syllable_ticks[self.syllable_slots[self.syllable_slots >= 0]] = 1.
        self.syllable, self.syl_error = nearest_attack(self.grid.times, self.syllable_times)
        self.stem_errors = {}
        for stem in STEMS:
            attacks = [x[0] for x in analysis.stem_onsets.get(stem, ())]
            self.stem_errors[stem] = nearest_attack(self.grid.times, attacks)[1]
        self.mix_error = nearest_attack(self.grid.times, [onset.time for onset in analysis.onsets])[1]
        self.tap_slots, self.tapped, self.covered = {}, np.zeros(len(self.times), dtype=bool), None
        self.guide_tier = False
        if self.guide is not None:
            from mofuchart.taps import snap_taps

            f = self.features
            evidence = np.maximum.reduce([f[f"on_{stem}"] for stem in STEMS] + [f["syl"]])
            self.tap_slots = snap_taps(self.guide, self.grid.times, self.grid.ticks, self.grid.periods, evidence)
            self.tapped[list(self.tap_slots)] = True
            self.covered = self.guide.covers(self.grid.times)

    def prepare(self, name, anchors, note_source):
        rules = DIFFICULTIES[name]
        model = self.models[name]
        if name not in self.base_scores:
            logits = (self.design @ model.full if self.analysis.syllables
                      else self.design[:, NO_SYLLABLES] @ model.no_syllables)
            self.base_scores[name] = blend_repeats(np.clip(logits, -MAX_LOG_ODDS, MAX_LOG_ODDS), self.repeats)
        odds = self.base_scores[name].copy()
        allowed = self.allowed
        if note_source == "vocals" and self.analysis.syllables:
            f = self.features
            # Every syllable claims its nearest tick and must be charted.
            lead = self.syllable_ticks
            sung = np.convolve((np.maximum(f["syl"], f["syl8"]) > .05).astype(float),
                               np.ones(2 * SUNG_REACH + 1), "same") > 0
            allowed = allowed & (~sung | (lead >= .3))
            odds += VOCAL_BONUS * lead + WORD_START_BONUS * f["syl_ws"] + SYLLABLE_FORCE * (lead >= .3)
            low_end = np.maximum(f["on_drums"], f["on_bass"]) * (f["on_other"] < .3)
            odds += ~sung * (MELODY_BONUS * f["on_other"] - LOW_END_PENALTY * low_end)
        elif note_source == "vocals":
            odds += VOCAL_BONUS * self.features["syl"]
        expected = np.where(allowed, 1 / (1 + np.exp(-odds)), 0.)
        guided = self.guide is not None
        if guided:
            allowed = (allowed & ~self.covered) | self.tapped
            keep_all = rules.rank >= self.guide.target_rank
            self.guide_tier = keep_all
            odds = odds + (TAP_FORCE if keep_all else TAP_BONUS) * self.tapped
            # A tapped cell expects what this tier's model expects of the cell
            # (at most its tap count), spread over the taps: a lower tier thins
            # a dense take like any busy passage instead of keeping it whole.
            cells = self.covered.reshape(-1, CELL).any(axis=1)
            taps = self.tapped.reshape(-1, CELL).sum(axis=1)
            target = np.minimum(expected.reshape(-1, CELL).sum(axis=1), taps)
            share = np.where(taps > 0, target / np.maximum(taps, 1), 0.)
            covered_expected = np.where(self.tapped.reshape(-1, CELL), share[:, None], 0.)
            expected = np.where(cells[:, None], covered_expected, expected.reshape(-1, CELL)).ravel()
        runs, window = None, 3
        if note_source == "vocals" and self.analysis.syllables:
            # Hard and below join syllables an 8th apart; Extreme a 16th apart.
            runs = (RUN_BONUS * lead * allowed, 8 if rules.rank <= 2 else 4)
            window = PHRASE_QUOTA_CELLS
        odds[np.isin(self.times, [event.time for event in anchors])] += NESTING_BONUS[rules.rank]
        prior = PRIORS[rules.rank]
        if note_source == "vocals" and self.analysis.syllables:
            tick_ms = 1000 * float(np.median(self.grid.periods)) / TICKS
            patterns = vocal_patterns(max(3, int(np.ceil(rules.min_gap_ms / tick_ms - 1e-6))))
        else:
            patterns = tuple(pattern for pattern in model.patterns if usable_pattern(pattern, rules.rank))
        gap = rules.min_gap_ms
        peaks = [(500, rules.burst), (1000, rules.peak), (2000, round(2 * prior.peak_2s)),
                 (4000, round(4 * prior.peak_4s))]
        if guided:
            # The tier's spacing and burst limits still apply: a take faster
            # than the tier allows loses its weakest taps.
            patterns = tuple(sorted(set(patterns) | tap_patterns(self.tapped, self.covered)))
        return TemplatePlan(
            self.times, odds, allowed, patterns, gap, peaks,
            support=self.support, active_gap=ACTIVE_GAP_MS[rules.rank], expected=expected,
            runs=runs, quota_window=window,
        )

    def events(self, chosen):
        sections, clusters, bars, phases, bar_starts = self.positions
        analysis = self.analysis
        chosen_set = {int(slot) for slot in chosen}
        # Quantized syllables keep their own slot; others match within 50 ms.
        syllables = {int(slot): index for index, slot in enumerate(self.syllable_slots) if int(slot) in chosen_set}
        claimed = set(syllables.values())
        for slot in chosen:
            index = int(self.syllable[slot])
            if (int(slot) not in syllables and index >= 0 and index not in claimed
                    and self.syl_error[slot] <= .05):
                syllables[int(slot)] = index
                claimed.add(index)
        triplets = {slot // TICKS for slot in chosen if slot % TICKS in (4, 8)}
        for slot in chosen:
            time, period = self.grid.times[slot], self.grid.periods[slot]
            evidence = {stem: float(self.features[f"on_{stem}"][slot]) for stem in STEMS}
            syllable = syllables.get(slot)
            if syllable is not None:
                source = "vocals"
                error = abs(self.grid.times[slot] - self.syllable_times[syllable])
                evidence["vocals"] = analysis.syllables[syllable].confidence
            else:
                source = max(evidence, key=evidence.get)
                error = self.stem_errors[source][slot]
                if not evidence[source]:
                    source = min(STEMS, key=lambda stem: self.stem_errors[stem][slot])
                    error = self.stem_errors[source][slot]
                    if error > .0495:
                        source = "mix" if self.mix_error[slot] <= .0495 else "pulse"
                        error = self.mix_error[slot]
                elif not np.isfinite(error):
                    error = self.mix_error[slot]
            yield Event(
                int(self.times[slot]), (slot % TICKS) / TICKS, float(bar_starts[slot]),
                (int(clusters[slot]), max(0, int(bars[slot]))), int(phases[slot]), int(sections[slot]),
                max(evidence.values()), float(min(error, 1.)), evidence["vocals"],
                beat=float(self.grid.beats[slot]), period=1000 * float(period),
                pitch=analysis.melody_at(time + .064), accent=.72 * evidence["drums"] + .28 * evidence["bass"],
                gesture_start=bool(syllable is not None and analysis.syllables[syllable].phrase_edge),
                source=source, ternary=slot // TICKS in triplets, melodic_attack=evidence["other"],
                syllable_index=syllable, **self.guide_fields(slot),
            )

    def guide_fields(self, slot):
        index = self.tap_slots.get(int(slot))
        if index is None:
            return {}
        from mofuchart.taps import hold_ms

        if not self.guide_tier:
            # Lower tiers thin the take and author their own simpler buttons.
            return dict(tapped=True)
        tap = self.guide.taps[index]
        return dict(tapped=True, guide_buttons=tap.buttons if self.guide.use_buttons else (),
                    guide_hold=hold_ms(tap, float(self.grid.periods[slot])) or -1, guide_multi=tap.multi)
