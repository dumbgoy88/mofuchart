"""Serializable analysis measurements. All times are in seconds."""

from dataclasses import dataclass, field


@dataclass
class TempoSegment:
    start: float
    bpm: float


@dataclass
class TimingMap:
    bpm: float
    beats: list[float]
    downbeats: list[float]
    segments: list[TempoSegment]
    meter: int
    confidence: float


@dataclass
class Onset:
    time: float
    confidence: float
    vocal: float
    percussion: float
    melody: float
    bass: float


@dataclass
class Section:
    start: float
    end: float
    label: str
    cluster: int
    intensity: float


@dataclass(frozen=True)
class VocalWord:
    text: str
    start: float
    end: float
    line: int
    confidence: float = 1.


@dataclass(frozen=True)
class Syllable:
    time: float
    confidence: float
    word: int | None = None
    text: str = ""
    word_start: bool = False
    stressed: bool = False
    phrase_edge: bool = False
    sustain: float = 0.


@dataclass
class Analysis:
    audio_hash: str
    duration: float
    loudness: float | None
    timing: TimingMap
    onsets: list[Onset]
    sections: list[Section]
    silence: list[list[float]]
    feature_step: float
    intensity: list[float]
    pitch: list[float | None]
    vocal_activity: list[float]
    separation: str
    stem_onsets: dict[str, list[list[float]]]

    melody_pitch: list[float | None] = field(default_factory=list)
    brightness: list[float] = field(default_factory=list)
    vocal_stem_activity: list[float] = field(default_factory=list)
    vocal_stem_onsets: list[list[float]] = field(default_factory=list)
    vocal_words: list[VocalWord] = field(default_factory=list)
    syllables: list[Syllable] | None = None
    vocal_timing: str | None = None
    vocal_language: str | None = None

    def is_vocal(self, seconds: float) -> bool:
        return self.vocal_activity[self.frame(seconds)] >= .16 and not self.is_silent(seconds)

    def melody_at(self, seconds: float) -> float | None:
        index = self.frame(seconds)
        if self.melody_pitch and not self.is_vocal(seconds):
            return self.melody_pitch[index]
        return self.pitch[index]

    @classmethod
    def from_dict(cls, data: dict) -> "Analysis":
        timing = TimingMap(**{
            **data["timing"],
            "segments": [TempoSegment(**part) for part in data["timing"]["segments"]],
        })
        return cls(**{
            **data, "timing": timing,
            "onsets": [Onset(**part) for part in data["onsets"]],
            "sections": [Section(**part) for part in data["sections"]],
            "vocal_words": [VocalWord(**part) for part in data.get("vocal_words", ())],
            "syllables": ([Syllable(**part) for part in data["syllables"]]
                          if data.get("syllables") is not None else None),
        })

    def frame(self, seconds: float) -> int:
        return max(0, min(len(self.intensity) - 1, round(seconds / self.feature_step)))

    def is_silent(self, seconds: float) -> bool:
        return any(start <= seconds < end for start, end in self.silence)
