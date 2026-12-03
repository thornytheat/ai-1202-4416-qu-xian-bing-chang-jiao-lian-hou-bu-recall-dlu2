from dataclasses import dataclass, field


@dataclass(frozen=True)
class StandbyRotationCandidate:
    entry: object
    match: object
    feature: object

    @property
    def roster_position(self):
        return self.entry.roster_position


@dataclass(frozen=True)
class StandbyRotationLine:
    candidate: StandbyRotationCandidate
    quantity: int
    reason: str

    def describe(self):
        coach_record = self.candidate.entry
        return {'identifier': coach_record.roster_position, 'title': coach_record.lesson_name, 'source': coach_record.source,
                'district': coach_record.rink_zone, 'category': coach_record.instructor_grade, 'quantity': self.quantity,
                'reason': self.reason, 'capacity': coach_record.class_places, 'headcount': coach_record.maximum_learners,
                'until': coach_record.booking_ends, 'signals': self.candidate.feature.describe(),
                'retrieval': self.candidate.match.describe()}


@dataclass(frozen=True)
class StandbyRotationDecision:
    lines: tuple[StandbyRotationLine, ...] = ()
    status: str = 'no_match'
    reasons: dict = field(default_factory=dict)
    details: dict = field(default_factory=dict)

    def describe(self):
        return {'status': self.status, 'items': [line.describe() for line in self.lines],
                'reason_counts': self.reasons, **self.details}


@dataclass(frozen=True)
class StandbyRotationDecisionInput:
    query: object
    demand: object
    at: int
    limit: int
    subject: str
    as_of_receipt: str
    events: tuple[dict, ...]
    control: dict
