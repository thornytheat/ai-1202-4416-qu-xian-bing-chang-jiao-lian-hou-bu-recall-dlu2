from dataclasses import dataclass

from ..storage import Problem, as_object, key, many, number, whole


@dataclass(frozen=True)
class CoachingRulesGate:
    selector: str
    subject: str
    kind: str
    booking_begins: int
    booking_ends: int
    reason: str

    @classmethod
    def read(cls, raw):
        roster_row = as_object(raw, 'restriction')
        selector = roster_row.get('selector')
        kind = roster_row.get('kind')
        if selector not in ('identifier', 'source', 'district', 'category', 'audience'):
            raise Problem('unknown_selector', 'restriction selector is not recognized')
        if (kind not in ('suspend', 'allow') or (selector == 'audience') != (kind == 'allow')):
            raise Problem('unknown_rule', 'allow rules require audience and suspension requires a catalog selector')
        opens = whole(roster_row.get('opens'), 'opens')
        closes = whole(roster_row.get('closes'), 'closes')
        if opens >= closes:
            raise Problem('invalid_window', 'restriction must have a positive interval')
        return cls(selector, key(roster_row.get('subject'), 'subject'), kind, opens, closes,
                   key(roster_row.get('reason'), 'reason'))


@dataclass(frozen=True)
class CoachingRulesDemand:
    rink_zone: str | None
    instructor_grade: str | None
    amount: int
    maximum_learners: float | None
    actor: str

    @classmethod
    def read(cls, raw, supervisor):
        district = key(raw['district'], 'district') if 'district' in raw else None
        category = key(raw['category'], 'category') if 'category' in raw else None
        amount = whole(raw.get('amount', 1), 'amount', 1, 100_000)
        measure = number(raw['headcount'], 'headcount') if 'headcount' in raw else None
        return cls(district, category, amount, measure, supervisor)


@dataclass(frozen=True)
class CoachingRulesReview:
    accepted: tuple
    reasons: dict[str, int]
    edition: dict
