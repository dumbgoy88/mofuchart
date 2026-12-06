"""Serializable analysis measurements. All times are in seconds."""

from dataclasses import dataclass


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
        })

    def frame(self, seconds: float) -> int:
        return max(0, min(len(self.intensity) - 1, round(seconds / self.feature_step)))

    def is_silent(self, seconds: float) -> bool:
        return any(start <= seconds < end for start, end in self.silence)
