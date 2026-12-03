from dataclasses import dataclass

from ..storage import Problem, as_object, key, number, whole

LABEL = 'punctuality'
CURRENT = 'pct'
LEGACY = 'ratio'


@dataclass(frozen=True)
class AttendanceHistoryObservation:
    roster_position: str
    sampled: int
    received: int
    schema: int
    unit: str
    value: float
    origin: str

    @classmethod
    def read(cls, raw):
        roster_row = as_object(raw, 'observation')
        if roster_row.get('field') != LABEL:
            raise Problem('unknown_feature', LABEL)
        sampled = whole(roster_row.get('sampled'), 'sampled')
        received = whole(roster_row.get('received'), 'received')
        if received < sampled:
            raise Problem('observation_clock_order', 'received before sampling')
        unit = key(roster_row.get('unit'), 'unit')
        schema = whole(roster_row.get('schema'), 'schema', 1, 100)
        ontime_stat_value = number(roster_row.get('value'), 'value')
        return cls(key(roster_row.get('identifier'), 'identifier'), sampled, received,
                   schema, unit, ontime_stat_value, key(roster_row.get('origin'), 'origin'))

    @property
    def unique_key(self):
        return self.roster_position, self.sampled, self.received, self.schema, self.origin


@dataclass(frozen=True)
class AttendanceHistoryFeature:
    value: float
    source: str
    age: int | None
    reason: str | None
    observations: tuple[tuple[str, int], ...] = ()

    def describe(self):
        return {'field': LABEL, 'value': self.value, 'unit': CURRENT, 'source': self.source,
                'age': self.age, 'reason': self.reason, 'observations': self.observations}
