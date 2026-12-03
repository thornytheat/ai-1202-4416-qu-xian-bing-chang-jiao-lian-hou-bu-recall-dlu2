from dataclasses import dataclass, field
from math import isfinite


@dataclass(frozen=True)
class CoachSearchMatch:
    roster_position: str
    strengths: tuple[tuple[str, float], ...]
    relevance: float
    coverage: float

    def describe(self):
        return {'relevance': round(self.relevance, 8), 'coverage': round(self.coverage, 6),
                'channels': {coach_name: round(ontime_stat_value, 6) for coach_name, ontime_stat_value in self.strengths}}


@dataclass(frozen=True)
class CoachSearchRetrieval:
    matches: tuple[CoachSearchMatch, ...]
    context_key: str
    channels: dict[str, int]
    reason: str | None
    diagnostics: dict = field(default_factory=dict)


def valid_scores(scores, group_size_permitted):
    return {coach_reference: ontime_stat_value for coach_reference, ontime_stat_value in scores.items() if coach_reference in group_size_permitted
            and isfinite(ontime_stat_value) and ontime_stat_value > 0}
