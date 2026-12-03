from dataclasses import asdict
from itertools import groupby

from ..storage import Problem, many
from .contracts import CoachingRulesGate, CoachingRulesReview
from .eligibility import prefilter


def compiled_gates(roster_rows):
    warnings = []
    parsed = []
    for position, roster_row in enumerate(many(roster_rows, 'rules'), 1):
        try:
            gate = CoachingRulesGate.read(roster_row)
            if gate.kind == 'allow':
                parts = gate.subject.split(':')
                if len(parts) != 2 or not all(parts) or parts[0] == 'reader':
                    raise Problem('invalid_grant', 'grant subject must be principal:role')
            parsed.append(gate)
        except Problem as error:
            warnings.append({'row': position, 'reason': error.code})
    by_subject = lambda rule: (rule.kind, rule.selector, rule.subject, rule.reason)
    merged = []
    for _, group in groupby(sorted(parsed, key=lambda r: (*by_subject(r), r.booking_begins, r.booking_ends)), key=by_subject):
        ranges = iter(group)
        attendance_current = next(ranges)
        for item in ranges:
            if item.booking_begins <= attendance_current.booking_ends:
                attendance_current = CoachingRulesGate(attendance_current.selector, attendance_current.subject, attendance_current.kind, attendance_current.booking_begins,
                               max(attendance_current.booking_ends, item.booking_ends), attendance_current.reason)
            else:
                merged.append(attendance_current)
                attendance_current = item
        merged.append(attendance_current)
    return merged, warnings


class CoachingRulesRestrictions:
    def __init__(self, settings):
        self.settings = settings

    def update(self, roster_transaction, assignment_sheet_form):
        rules = assignment_sheet_form.get('rules')
        parsed, assignment_sheet_rejects = compiled_gates(rules)
        # An invalid replacement must never silently drop an active closure or ACL.
        if assignment_sheet_rejects:
            raise Problem('invalid_restrictions', f'invalid policy rows: {assignment_sheet_rejects}')
        roster_edition = roster_transaction.append('restrictions', assignment_sheet_form.get('expected_generation'), assignment_sheet_form.get('effective_at'),
                            [asdict(gate) for gate in parsed])
        return {'edition': roster_edition.marker, 'rules': len(parsed), 'rejected': assignment_sheet_rejects}

    def apply(self, roster_transaction, coach_entries, lesson_case_terms, lesson_case_demand, at):
        roster_edition = roster_transaction.edition('restrictions', at=at)
        gates = tuple(CoachingRulesGate(**rule) for rule in roster_edition.value or ())
        assignment_sheet_issued, assignment_sheet_rejects = prefilter(coach_entries, gates, lesson_case_terms, lesson_case_demand, at, self.settings)
        return CoachingRulesReview(assignment_sheet_issued, assignment_sheet_rejects, roster_edition.marker)

    def covers(self, roster_transaction, supervisor_principal, coach_entries, at):
        from .eligibility import active_policy, blocked

        stored = roster_transaction.edition('restrictions', at=at)
        grants, suspended = active_policy(tuple(CoachingRulesGate(**roster_row) for roster_row in stored.value or ()), at, supervisor_principal)
        return {coach.roster_position for coach in coach_entries if coach.booking_begins <= at < coach.booking_ends and
                grants.intersection(coach.skating_roles) and not blocked(coach, suspended)}
