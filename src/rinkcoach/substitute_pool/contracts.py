from dataclasses import dataclass

from ..storage import Problem, as_object, key, many, number, whole

MEASURE = 'headcount'


def words(roster_row, field, default=None):
    supplied = roster_row.get(field, [] if default is None else default)
    return tuple(sorted({key(ontime_stat_value, field) for ontime_stat_value in many(supplied, field, 64)}))


@dataclass(frozen=True)
class SubstitutePoolEntry:
    roster_position: str
    lesson_name: str
    lesson_notes: str
    source: str
    rink_zone: str
    instructor_grade: str
    lesson_tags: tuple[str, ...]
    skating_roles: tuple[str, ...]
    booking_begins: int
    booking_ends: int
    class_places: int
    maximum_learners: float
    historic_punctuality: float
    licence_grade: float
    roster_flags: tuple[str, ...]
    scheduling_team: str

    @classmethod
    def read(cls, raw):
        roster_row = as_object(raw, 'catalog entry')
        opens = whole(roster_row.get('opens'), 'opens')
        closes = whole(roster_row.get('closes'), 'closes')
        if closes <= opens:
            raise Problem('invalid_window', 'entry closes must be after opens')
        return cls(
            roster_position=key(roster_row.get('identifier'), 'identifier'), lesson_name=key(roster_row.get('title'), 'title', 240),
            lesson_notes=key(roster_row.get('detail'), 'detail', 3000), source=key(roster_row.get('source'), 'source'),
            rink_zone=key(roster_row.get('district'), 'district'), instructor_grade=key(roster_row.get('category'), 'category'),
            lesson_tags=words(roster_row, 'tags'), skating_roles=words(roster_row, 'audience', ['public']),
            booking_begins=opens, booking_ends=closes, class_places=whole(roster_row.get('capacity'), 'capacity', 0, 1_000_000),
            maximum_learners=number(roster_row.get(MEASURE), MEASURE), historic_punctuality=number(roster_row.get('fallback'), 'fallback'),
            licence_grade=number(roster_row.get('quality'), 'quality', 0.0, 1.0), roster_flags=words(roster_row, 'flags'),
            scheduling_team=key(roster_row.get('partner', roster_row.get('source')), 'partner'),
        )

    @classmethod
    def from_snapshot(cls, roster_row):
        return cls(**(roster_row | {field: tuple(roster_row[field]) for field in ('lesson_tags', 'skating_roles', 'roster_flags')}))


@dataclass(frozen=True)
class SubstitutePoolChange:
    row: int
    roster_position: str
    sequence: int
    entry: SubstitutePoolEntry | None
