from dataclasses import replace
from time import time

from .storage import CoachLedger, Problem, as_object, fingerprint, key, number, whole
from .lesson_requests.service import LessonRequestsRewriter
from .substitute_pool.service import SubstitutePoolCatalog
from .coaching_rules.contracts import CoachingRulesDemand
from .coaching_rules.service import CoachingRulesRestrictions
from .coach_search.service import CoachSearchFinder
from .attendance_history.service import AttendanceHistoryObservations, freshness, selection_counts
from .standby_rotation.service import StandbyRotationDeskDecision
from .cover_sheet.contracts import CoverSheetBinding
from .cover_sheet.service import CoverSheetReceipts



class CoachDesk:
    def __init__(self, path, settings, clock=None):
        self.clock = clock or (lambda: int(time()))
        self.settings = settings
        self.ledger = CoachLedger(path)
        self.rewrite = LessonRequestsRewriter()
        self.catalog = SubstitutePoolCatalog()
        self.policies = CoachingRulesRestrictions(settings)
        self.finder = CoachSearchFinder(settings)
        self.features = AttendanceHistoryObservations(settings)
        self.decider = StandbyRotationDeskDecision(settings)
        self.receipts = CoverSheetReceipts(settings)
        self.experiments = None
        self.commands = {'stage': self.catalog.stage, 'publish': self.catalog.publish, 'restore': self.catalog.restore,
                         'lexicon': self.rewrite.update, 'restrictions': self.policies.update,
                         'observations': self.features.append}
        self.streams = ['catalog', 'lexicon', 'restrictions', 'observations']
        if self.experiments is not None:
            self.streams.append('experiments')
            self.commands['experiment'] = self.experiments.update

    def manage(self, action, assignment_sheet_form):
        ice_lesson_endpoint = self.commands.get(action)
        if ice_lesson_endpoint is None:
            raise Problem('operation_missing', action, 404)
        with self.ledger.transaction(writing=True) as roster_transaction:
            return ice_lesson_endpoint(roster_transaction, as_object(assignment_sheet_form, 'administrative document'))

    def editions(self):
        with self.ledger.transaction() as roster_transaction:
            now = self.clock()
            return {coach_name: {'active': roster_transaction.edition(coach_name, at=now).marker, 'head': roster_transaction.edition(coach_name).marker}
                    for coach_name in self.streams}

    def _live(self, roster_transaction, now):
        live = {coach_name: roster_transaction.edition(coach_name, at=now).marker for coach_name in self.streams}
        return live | {'settings': fingerprint(self.settings)}

    def _request(self, assignment_sheet_form, now):
        roster_data = as_object(assignment_sheet_form, 'query')
        group_size_permitted = {'text', 'scope', 'request_id', 'subject', 'at', 'amount', 'limit', 'district', 'category',
                   'headcount', 'from_request', 'experiment'}
        unknown = sorted(roster_data.keys() - group_size_permitted)
        if unknown:
            raise Problem('unrecognized_query_field', ', '.join(unknown))
        substitute_result = {coach_name: key(roster_data[coach_name], coach_name) for coach_name in ('scope', 'district', 'category', 'from_request', 'experiment') if coach_name in roster_data}
        substitute_result['request_id'] = key(roster_data.get('request_id'), 'request_id')
        substitute_result['subject'] = key(roster_data.get('subject', substitute_result['request_id']), 'subject')
        substitute_result['text'] = key(roster_data.get('text'), 'text', 420)
        substitute_result['limit'] = whole(roster_data.get('limit', 4), 'limit', 1, self.settings['display_limit'])
        substitute_result['amount'] = whole(roster_data.get('amount', 1), 'amount', 1, self.settings['max_request'])
        if 'headcount' in roster_data:
            substitute_result['headcount'] = number(roster_data['headcount'], 'headcount')
        if 'at' in roster_data:
            substitute_result['at'] = whole(roster_data['at'], 'at', high=now)
        return substitute_result

    def search(self, assignment_sheet_form, supervisor):
        supervisor = key(supervisor, 'actor')
        with self.ledger.transaction(writing=True) as roster_transaction:
            now = self.clock()
            lesson_case = self._request(assignment_sheet_form, now)
            digest = self.receipts.request_key(lesson_case)
            lesson_case.setdefault('at', now)
            live = self._live(roster_transaction, now)
            existing = self.receipts.cached(roster_transaction, supervisor, lesson_case['request_id'], digest, live)
            if existing is not None:
                return self.receipts.recheck(roster_transaction, existing, supervisor, now, self.catalog, self.policies)
            return self.execute(roster_transaction, supervisor, lesson_case, now, live, digest)

    def candidates_at(self, roster_transaction, lesson_case_demand, as_of, now):
        roster_version, coach_entries = self.catalog.at(roster_transaction, as_of)
        if as_of != now:
            # Grant history is usable only when the principal still has access.
            permitted = self.policies.covers(roster_transaction, lesson_case_demand.actor, coach_entries, now)
            coach_entries = tuple(item for item in coach_entries if item.roster_position in permitted)
            if self.settings['citations']:
                attendance_current = {item.roster_position: item for item in self.catalog.at(roster_transaction, now)[1]}
                coach_entries = tuple(item for item in coach_entries if attendance_current.get(item.roster_position) == item)
        return roster_version, coach_entries

    def execute(self, journal, supervisor_principal, lesson_case, seen, live, digest):
        # One SQL snapshot covers every work stage, including the receipt at the end.
        instant = lesson_case['at']
        actor_request = CoachingRulesDemand.read(lesson_case,supervisor_principal)
        published, coach_entries = self.candidates_at(journal, actor_request, instant, seen)
        memory = self.previous_turn(journal, supervisor_principal, lesson_case, seen, live)
        lesson_case_terms = self.rewrite.prepare(journal,lesson_case,instant,memory)
        clearance = self.policies.apply(journal,coach_entries,lesson_case_terms,actor_request,instant)
        versions = dict(zip(('catalog','lexicon','restrictions'),(published,lesson_case_terms.edition,clearance.edition)))
        results = self.finder.search(lesson_case_terms,clearance.accepted,versions)
        relevant = {card.roster_position for card in results.matches}
        coach_candidates = tuple(filter(lambda item: item.roster_position in relevant,clearance.accepted))
        ontime_stat_signals, feature_map = self.features.at(journal,coach_candidates,instant)
        versions.update(observations=ontime_stat_signals)
        assignment_sheet_selection = self.decide_live(journal, actor_request, lesson_case, live, versions, seen, lesson_case_terms, results, coach_candidates, feature_map)
        binding = CoverSheetBinding(versions,live,results.context_key)
        return self.receipts.write(journal,supervisor_principal,lesson_case,digest,lesson_case_terms,results,clearance,assignment_sheet_selection,binding)


    def previous_turn(self, journal, reader, lesson_case, now, versions):
        coach_ref = lesson_case.get('from_request')
        if coach_ref is None:
            return ()
        cached = self.receipts.retrieve(journal,reader,coach_ref,versions)
        checked = self.receipts.recheck(journal,cached,reader,now,self.catalog,self.policies)
        if checked['as_of'] > lesson_case['at'] or checked['subject'] != lesson_case['subject']:
            raise Problem('invalid_conversation','previous turn must refer to same earlier subject',409)
        return checked['context_terms']

    def decide_live(self, roster_transaction, lesson_case_demand, lesson_case, live, revisions, now, words, recall, coach_entries, values):
        when = lesson_case['at']
        backup_events = self.receipts.history(roster_transaction, lesson_case_demand.actor, lesson_case['subject'], when)
        trial = self.experiments
        control = trial.assignment(roster_transaction, lesson_case, lesson_case_demand, when, now) if trial else None
        picked = self.decider.choose(coach_entries,recall.matches,values,words,lesson_case_demand,lesson_case,when,backup_events,control)
        if trial and picked.lines:
            revisions['experiments'] = live['experiments']
            trial.log_display(roster_transaction,control,picked.details['routing'],now)
        picked.details['signal_summary'] = selection_counts(values)
        picked.details['signal_freshness'] = freshness(values,self.settings['feature_ttl'])
        return picked

    def receipt(self, supervisor, request_id):
        with self.ledger.transaction() as roster_transaction:
            now = self.clock()
            substitute_result = self.receipts.retrieve(roster_transaction, supervisor, key(request_id, 'request_id'), self._live(roster_transaction, now))
            return self.receipts.recheck(roster_transaction, substitute_result, supervisor, now, self.catalog, self.policies)

    def feedback(self, supervisor, assignment_sheet_form):
        with self.ledger.transaction(writing=True) as roster_transaction:
            now = self.clock()
            return self.receipts.feedback(roster_transaction, supervisor, assignment_sheet_form, now, self._live(roster_transaction, now),
                                          lambda substitute_result: self.receipts.recheck(roster_transaction, substitute_result, supervisor, now, self.catalog, self.policies))
