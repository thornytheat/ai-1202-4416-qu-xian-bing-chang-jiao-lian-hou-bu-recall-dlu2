import json

from ..storage import Problem, encoded, fingerprint
from .audit import action_signature, assemble, event_target, occurrences, outcome_view, verified
from .contracts import CoverSheetAction


class CoverSheetReceipts:
    def __init__(self, settings):
        self.settings = settings

    def request_key(self, lesson_case):
        # An omitted time stays absent from the retry signature.
        return fingerprint(lesson_case)

    def cached(self, roster_transaction, supervisor, request_id, digest, editions):
        roster_previous = roster_transaction.receipt(supervisor, request_id)
        if roster_previous is None:
            return None
        token, substitute_result = roster_previous
        if digest != token:
            raise Problem('request_conflict', 'same request_id with different parameters', 409)
        return verified(substitute_result, editions)

    def retrieve(self, roster_transaction, supervisor, request_id, editions):
        stored = roster_transaction.receipt(supervisor, request_id)
        if stored is None:
            raise Problem('receipt_missing', 'no receipt for the current reader', 404)
        return verified(stored[1], editions)

    def write(self, roster_transaction, supervisor, lesson_case, digest, lesson_case_terms, coach_hits, ice_lesson_review, assignment_sheet, binding):
        substitute_result = assemble(lesson_case, lesson_case_terms, coach_hits, ice_lesson_review, assignment_sheet, binding, outcome_view)
        roster_transaction.save_receipt(supervisor, lesson_case['request_id'], digest, substitute_result)
        return json.loads(encoded(substitute_result))

    def recheck(self, roster_transaction, substitute_result, supervisor, now, roster, ice_lesson_constraints):
        saved = {line['identifier'] for line in substitute_result['cover_instructors']}
        if not saved:
            return substitute_result
        generation = substitute_result['binding']['query_editions']['catalog']['generation']
        published, current_entries = roster.at(roster_transaction, now)
        if generation != published['generation'] and not self.settings['citations']:
            current_entries = roster.at(roster_transaction, substitute_result['as_of'])[1]
        targets = tuple(coach for coach in current_entries if coach.roster_position in saved)
        group_size_permitted = ice_lesson_constraints.covers(roster_transaction, supervisor, targets, now)
        if saved != group_size_permitted:
            raise Problem('eligibility_changed', 'cited or selected entries are no longer available', 409)
        return substitute_result

    def history(self, roster_transaction, supervisor, subject, at):
        return occurrences(roster_transaction, supervisor, subject, at, self.settings['event_horizon'], self.settings['actions'],
                           self.settings['shared_history'])

    def feedback(self, roster_transaction, supervisor, raw, time, editions, recheck):
        action = CoverSheetAction.read(raw)
        if self.settings['shared_history'] and supervisor not in self.settings['feedback_authorities']:
            raise Problem('feedback_authority_required', 'shared attendance requires staff', 403)
        if action.kind not in self.settings['actions']:
            raise Problem('unknown_feedback', action.kind)
        signature = action_signature(action)
        roster_previous = roster_transaction.action(supervisor, action.action_id)
        if roster_previous is not None:
            if json.loads(roster_previous['extra'])['signature'] != signature:
                raise Problem('action_conflict', action.action_id, 409)
            return {'action_id': action.action_id, 'recorded_at': roster_previous['happened'], 'duplicate': True}
        answer = recheck(self.retrieve(roster_transaction, supervisor, action.request_id, editions))
        if time < answer['as_of']:
            raise Problem('early_feedback', 'feedback cannot precede the decision')
        group_size_target = event_target(answer, action.item_id, action.kind)
        routing = answer['details'].get('routing', {})
        roster_transaction.save_action(supervisor, action.action_id, action.request_id, group_size_target, action.kind, time,
                       {'signature': signature, 'subject': answer['subject'], 'note': action.note,
                        'variant': routing.get('variant'), 'experiment': routing.get('name')})
        return {'action_id': action.action_id, 'recorded_at': time, 'duplicate': False}
