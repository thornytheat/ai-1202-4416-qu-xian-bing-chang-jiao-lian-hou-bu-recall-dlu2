from collections import Counter
from dataclasses import asdict
import json

from ..storage import Problem, fingerprint
from .contracts import CoverSheetBinding


OUTPUT = 'cover_instructors'


def assemble(lesson_case, lesson_case_terms, coach_hits, ice_lesson_review, assignment_sheet, binding, lookup):
    substitute_result = assignment_sheet.describe()
    receipts = dict(as_of=lesson_case['at'],request_id=lesson_case['request_id'],subject=lesson_case['subject'],
                    outcome=substitute_result.pop('status'),details=substitute_result,eligible_count=len(ice_lesson_review.accepted))
    views = substitute_result.pop('items')
    receipts['cover_instructors'] = views
    receipts['selection'] = lookup(views,lesson_case,substitute_result)
    receipts['binding'] = binding.describe()
    receipts['rejected'] = ice_lesson_review.reasons
    receipts['retrieval'] = dict(fallback=coach_hits.reason,channels=coach_hits.channels,diagnostics=coach_hits.diagnostics)
    receipts['query'] = {key:ontime_stat_value for key,ontime_stat_value in zip(('normalized','replacements','anchors'),(lesson_case_terms.text,lesson_case_terms.replacements,lesson_case_terms.anchors))}
    receipts['context_terms'] = list(dict.fromkeys(lesson_case_terms.terms+lesson_case_terms.context_terms))
    receipts['referenced_receipt'] = lesson_case.get('from_request') if lesson_case_terms.continuation else None
    return receipts


def verified(substitute_result, versions):
    assignment_sheet_form = substitute_result['binding']
    holder = CoverSheetBinding(assignment_sheet_form['query_editions'], assignment_sheet_form['live_editions'], assignment_sheet_form['retrieval_key'])
    outdated = holder.outdated(versions)
    if outdated:
        raise Problem('edition_changed', ', '.join(outdated), 409)
    return substitute_result


def event_target(substitute_result, item, kind):
    if kind == 'zero_results':
        if item or substitute_result[OUTPUT]:
            raise Problem('unexpected_result_feedback', 'zero_results requires an empty result')
        return ''
    if item not in {line['identifier'] for line in substitute_result[OUTPUT]}:
        raise Problem('item_not_presented', 'item is not part of this receipt')
    return substitute_result['details'].get('delivery_keys', {}).get(item, item)


def occurrences(roster_transaction, supervisor, subject, at, window, kinds, global_events):
    bounds = max(0,at-window),at
    lesson_case_terms = 'SELECT * FROM actions WHERE happened>? AND happened<=? ORDER BY happened DESC,action_id'
    matched = []
    for action in roster_transaction.sql.execute(lesson_case_terms,bounds):
        scope = global_events or (action['principal']==supervisor and json.loads(action['extra'])['subject']==subject)
        if scope and action['kind'] in kinds:
            matched.append({coach_name:action[coach_name] for coach_name in ('kind','item_id','happened')})
            if len(matched)==4000:
                break
    return tuple(matched)


def action_signature(action):
    return fingerprint(asdict(action))


def pick_totals(picks):
    assignment_sheet_chosen = Counter()
    allocated = 0
    for item in picks:
        assignment_sheet_chosen[item['source']] += 1
        allocated += item['quantity']
    return assignment_sheet_chosen, allocated


def outcome_view(picks, lesson_case, roster_data):
    return {'coach_order': [item['identifier'] for item in picks],
            'best_recorded_punctuality': max((item['signals']['value'] for item in picks), default=None)}
