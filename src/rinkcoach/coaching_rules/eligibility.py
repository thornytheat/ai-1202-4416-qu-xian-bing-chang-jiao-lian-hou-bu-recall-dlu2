from collections import Counter, defaultdict

from ..lesson_requests.contracts import fold


def active_policy(gates, at, supervisor):
    suspended = defaultdict(list)
    audience = {'public'}
    for gate in gates:
        if not gate.booking_begins <= at < gate.booking_ends:
            continue
        if gate.kind == 'allow':
            supervisor_principal, role = gate.subject.split(':', 1)
            if supervisor_principal == supervisor:
                audience.add(role)
        else:
            suspended[(gate.selector, gate.subject)].append(gate.reason)
    return audience, suspended


def blocked(coach, policies):
    # Item-level documentation wins over location-wide restrictions in explanations.
    for coach_name in ('identifier', 'source', 'district', 'category'):
        coach_hits = policies.get((coach_name, getattr(coach, {'identifier': 'roster_position', 'district': 'rink_zone', 'category': 'instructor_grade'}.get(coach_name, coach_name))))
        if coach_hits:
            return sorted(coach_hits)[0]
    return None


def prefilter(coach_entries, gates, lesson_case_terms, lesson_case_demand, at, settings):
    viewer, lock_table = active_policy(gates, at, lesson_case_demand.actor)
    by_result = defaultdict(list)
    for coach_record in coach_entries:
        scopes = set(coach_record.skating_roles)
        if scopes & viewer:
            suspension = blocked(coach_record, lock_table)
            if suspension is None:
                suspension = structural_reason(coach_record, lesson_case_demand, lesson_case_terms, at)
            if suspension is None:
                suspension = domain_reason(coach_record, lesson_case_demand, settings)
            by_result[suspension].append(coach_record)
    inventory = tuple(by_result.pop(None, ()))
    return inventory, {cause: len(by_result[cause]) for cause in sorted(by_result)}


def structural_reason(coach, lesson_case_demand, lesson_case_terms, at):
    if not coach.booking_begins <= at < coach.booking_ends:
        return 'window_closed'
    if lesson_case_demand.rink_zone and coach.rink_zone != lesson_case_demand.rink_zone:
        return 'district_mismatch'
    if lesson_case_demand.instructor_grade and coach.instructor_grade != lesson_case_demand.instructor_grade:
        return 'category_mismatch'
    if coach.class_places <= 0:
        return 'no_capacity'
    source = fold(' '.join((coach.roster_position, coach.lesson_name, coach.lesson_notes, *coach.lesson_tags)))
    if lesson_case_terms.anchors and not all(anchor in source for anchor in lesson_case_terms.anchors):
        return 'wrong_model'
    if any(term in source for term in lesson_case_terms.excluded):
        return 'excluded_phrase'
    return None


def domain_reason(coach, lesson_case_demand, settings):
    if 'coach_cert_expired' in coach.roster_flags:
        return 'licence_requires_renewal'
    if lesson_case_demand.maximum_learners is not None and coach.maximum_learners < lesson_case_demand.maximum_learners:
        return 'lesson_size_not_supported'
    return None
