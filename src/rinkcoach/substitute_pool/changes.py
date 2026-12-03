from collections import defaultdict
from dataclasses import asdict

from ..storage import Problem, as_object, key, many, whole
from .contracts import SubstitutePoolChange, SubstitutePoolEntry


def change_feed(roster_rows):
    accepted = defaultdict(list)
    assignment_sheet_rejects = []
    for line, raw in enumerate(many(roster_rows, 'changes'), 1):
        try:
            roster_row = as_object(raw, 'change')
            coach_reference = key(roster_row.get('identifier'), 'identifier')
            operation = roster_row.get('operation')
            sequence = whole(roster_row.get('sequence'), 'sequence', 1)
            if operation not in ('upsert', 'withdraw'):
                raise Problem('bad_operation', 'use upsert or withdraw')
            coach = SubstitutePoolEntry.read(roster_row) if operation == 'upsert' else None
            accepted[coach_reference].append(SubstitutePoolChange(line, coach_reference, sequence, coach))
        except Problem as error:
            assignment_sheet_rejects.append({'row': line, 'reason': error.code})
    return accepted, assignment_sheet_rejects


def consolidate(roster_rows, roster_previous):
    from heapq import heapify, heappop

    incoming, issues = change_feed(roster_rows)
    substitute_result = roster_previous.copy()
    signed = []
    for coach_ref in sorted(incoming):
        queue = [(-delta.sequence, delta.row, delta.entry) for delta in incoming[coach_ref]]
        heapify(queue)
        clock, origin, coach = heappop(queue)
        colliding = [(origin, coach)]
        while queue and clock == queue[0][0]:
            _, source, coach_candidate = heappop(queue)
            colliding.append((source, coach_candidate))
        unmatched = any(coach != coach_candidate for _, coach_candidate in colliding)
        if unmatched:
            for source, _ in colliding:
                issues.append({'row': source, 'reason': 'conflicting_change'})
            continue
        new_head = -clock
        earlier = roster_previous.get(coach_ref)
        if earlier and new_head <= earlier['sequence']:
            stored_entry = earlier['entry']
            restored = SubstitutePoolEntry.from_snapshot(stored_entry) if stored_entry else None
            if restored != coach or new_head < earlier['sequence']:
                issues.append({'row': origin, 'reason': 'stale_row_sequence'})
            continue
        substitute_result[coach_ref] = {'sequence': new_head, 'entry': None if coach is None else asdict(coach)}
        signed.append(coach_ref)
    issues.sort(key=lambda review: review['row'])
    return substitute_result, issues, signed


def restore_heads(prior, latest):
    reset = {coach_ref: dict(roster_row) for coach_ref,roster_row in prior.items()}
    for coach_ref, item in latest.items():
        content = reset.get(coach_ref)
        if content is None:
            reset[coach_ref] = {'sequence':item['sequence'],'entry':None}
        elif content['sequence'] < item['sequence']:
            content['sequence'] = item['sequence']
    return reset


def visible_entries(roster_version):
    source = roster_version.value or {}
    return tuple(SubstitutePoolEntry.from_snapshot(item['entry']) for _, item in sorted(source.items()) if item['entry'] is not None)
