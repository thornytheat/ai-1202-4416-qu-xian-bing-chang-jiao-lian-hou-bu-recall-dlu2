from collections import Counter
from dataclasses import replace
from itertools import groupby
from math import log1p

from .contracts import StandbyRotationDecision, StandbyRotationLine


def ordered(coach_candidates, penalty):
    return sorted(coach_candidates, key=lambda item: (*penalty(item), -item.match.relevance, item.roster_position))


def allocate(coach_candidates, limit, amount, reason):
    remaining = amount
    accepted = []
    for coach_candidate in coach_candidates:
        allocated = min(remaining, coach_candidate.entry.class_places)
        if allocated > 0:
            accepted.append(StandbyRotationLine(coach_candidate, allocated, reason))
            remaining -= allocated
        if remaining == 0 or len(accepted) == limit:
            break
    return tuple(accepted), remaining


def placed(rink_records, limit, quantity, why):
    return tuple(StandbyRotationLine(item, quantity, why) for item in rink_records[:limit])


def diversify(rink_records, limit, per_group, attribute, penalty):
    remaining = list(rink_records)
    used = Counter()
    assignment_sheet_issued = []
    while remaining and len(assignment_sheet_issued) < limit:
        valid = [item for item in remaining if used[getattr(item.entry, attribute)] < per_group]
        if not valid:
            break
        choice = min(valid, key=lambda c: (*penalty(c, used[getattr(c.entry, attribute)]),
                                           -c.match.relevance, c.roster_position))
        used[getattr(choice.entry, attribute)] += 1
        remaining.remove(choice)
        assignment_sheet_issued.append(choice)
    return assignment_sheet_issued, dict(used)


def plan(coach_candidates, view, settings):
    if not coach_candidates:
        return StandbyRotationDecision(reasons={'no_candidates': 1})
    return decide(coach_candidates, view, settings)


def decide(coach_candidates, view, settings):
    cutoff = view.at - settings['cooldown_seconds']
    latest = {}
    for roster_row in view.events:
        if roster_row['kind'] in ('no_show', 'completed'):
            latest[roster_row['item_id']] = max(latest.get(roster_row['item_id'], (0, '')),
                                         (roster_row['happened'], roster_row['kind']))
    def on_hold(item):
        event = latest.get(item.roster_position)
        return event and event[1] == 'no_show' and event[0] > cutoff

    reachable = [item for item in coach_candidates if not on_hold(item) and item.entry.class_places >= view.demand.amount]
    choices = ordered(reachable, lambda item: (-item.feature.value, item.feature.reason is not None, -item.entry.licence_grade))
    return StandbyRotationDecision(placed(choices, view.limit, view.demand.amount, 'active_substitute'),
                    'cover_ready' if choices else 'no_substitute', reasons={'cooling_down': sum(bool(on_hold(c)) for c in coach_candidates)})


def explain(plan, coach_candidates, view):
    names = {possible.roster_position for possible in coach_candidates}
    updates = sum(log['kind']=='no_show' and log['item_id'] in names for log in view.events)
    return {'roster_size':len(names),'recent_roster_absences':updates,
            'committed_instructor_groups':[line.candidate.entry.instructor_grade for line in plan.lines]}
