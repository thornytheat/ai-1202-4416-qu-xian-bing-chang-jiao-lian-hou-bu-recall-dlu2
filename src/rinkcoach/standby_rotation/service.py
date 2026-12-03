from math import isfinite

from ..storage import Problem
from .contracts import StandbyRotationCandidate, StandbyRotationDecisionInput
from .selection import explain, plan


class StandbyRotationDeskDecision:
    def __init__(self, settings):
        self.settings = settings

    def choose(self, coach_entries, coach_hits, ontime_stat_signals, inquiry, lesson_case_demand, lesson_case, at, backup_events, control=None):
        by_identifier = {coach.roster_position: coach for coach in coach_entries}
        coach_candidates = []
        for match in coach_hits:
            item = by_identifier.get(match.roster_position)
            ontime_stat_feature = ontime_stat_signals.get(match.roster_position)
            if item is None or ontime_stat_feature is None:
                raise Problem('candidate_context_changed', 'inconsistent catalog, retrieval or feature input', 409)
            coach_candidates.append(StandbyRotationCandidate(item, match, ontime_stat_feature))
        environment = StandbyRotationDecisionInput(inquiry, lesson_case_demand, at, lesson_case['limit'], lesson_case['subject'],
                                    lesson_case['request_id'], tuple(backup_events), control or {})
        assignment_sheet_selection = plan(tuple(coach_candidates), environment, self.settings)
        self.validate(assignment_sheet_selection, by_identifier, environment)
        assignment_sheet_selection.details['allocation_notes'] = explain(assignment_sheet_selection, coach_candidates, environment)
        return assignment_sheet_selection

    def validate(self, plan_result, indexed, lesson_case):
        encountered = {}
        for line in plan_result.lines:
            coach_candidate = line.candidate
            item = coach_candidate.roster_position
            if item in encountered or len(encountered) >= lesson_case.limit:
                raise Problem('invalid_selection_count','too many recommendations',409)
            if not (0 < line.quantity <= indexed[item].class_places and isfinite(coach_candidate.feature.value)):
                raise Problem('invalid_selection_quantity','quantity exceeds catalog',409)
            encountered[item] = line.quantity
        if self.settings.get('collective_amount') and lesson_case.demand.amount < sum(encountered.values()):
            raise Problem('invalid_selection_quantity','suggested units exceed requested units',409)
        self.verify_evidence(plan_result,indexed)

    def verify_evidence(self, plan_result, indexed):
        identifiers = [line.candidate.roster_position for line in plan_result.lines]
        if not self.settings['citations']:
            return
        source_ids = []
        for span in plan_result.details.get('citations', ()):
            coach_ref = span['identifier']
            coach = indexed.get(coach_ref)
            if coach is None or coach.lesson_notes[span['start']:span['end']] != span['quote']:
                raise Problem('citation_changed', 'citation no longer maps to its exact source', 409)
            source_ids.append(coach_ref)
        if source_ids != identifiers:
            raise Problem('citation_missing', 'every answer must have the matching source span', 409)
