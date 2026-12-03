from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rinkcoach.fixtures import load_scenario, load_settings
from rinkcoach.storage import CoachLedger, Problem
from rinkcoach.coaching_rules.contracts import CoachingRulesDemand
from rinkcoach.coaching_rules.service import CoachingRulesRestrictions, compiled_gates
from rinkcoach.substitute_pool.contracts import SubstitutePoolEntry
from rinkcoach.lesson_requests.contracts import LessonRequestsInquiry


class TestEligibility(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ledger = CoachLedger(Path(tmp.name)/'filter.sqlite3')
        self.guard = CoachingRulesRestrictions(load_settings())
        self.seed = load_scenario()
        self.at = self.seed['query']['at']
        self.entries = tuple(SubstitutePoolEntry.read(row) for row in self.seed['catalog']['changes'])
        self.target = self.entries[0]
        self.query = LessonRequestsInquiry('phrase', ('phrase',), (), (), (), (), {'generation': 0})
        self.demand = CoachingRulesDemand(None, None, 1, None, 'reader')

    def validate(self, eggs, request=None, time=None, query=None):
        with self.ledger.transaction() as tx:
            return self.guard.apply(tx, eggs, query or self.query, request or self.demand, self.at if time is None else time)

    def load(self, rules, generation=0):
        with self.ledger.transaction(writing=True) as tx:
            return self.guard.update(tx, dict(rules=rules, expected_generation=generation, effective_at=0))

    def test_adjacent_windows_are_half_open(self):
        # TRAP-23
        early = replace(self.target, booking_begins=self.at-1, booking_ends=self.at, roster_position='early')
        late = replace(self.target, booking_begins=self.at, booking_ends=self.at+1, roster_position='late')
        check = self.validate([early, late])
        self.assertEqual([entry.roster_position for entry in check.accepted], ['late'])
        self.assertEqual(check.reasons['window_closed'], 1)

    def test_visibility_masks_without_reporting_private_titles(self):
        personal = replace(self.target, skating_roles=('supervisor',))
        self.assertEqual(self.validate([personal]).reasons, {})
        grant = {'kind':'allow','selector':'audience','subject':'staff:supervisor',
                 'opens':self.at,'closes':self.at+5,'reason':'shift_membership'}
        self.load([grant])
        staff = replace(self.demand, actor='staff')
        self.assertEqual(self.validate([personal], staff).accepted, (personal,))
        self.assertFalse(self.validate([personal], staff, self.at+5).accepted)
        self.assertFalse(self.validate([personal]).accepted)

    def test_identifier_suspension_wins_over_broad_restriction(self):
        generic = {'kind':'suspend','selector':'source','subject':self.target.source,
                   'opens':self.at,'closes':self.at+50,'reason':'general_hold'}
        exact = generic | {'selector':'identifier','subject':self.target.roster_position,'reason':'signed_withdrawal'}
        self.load([generic, exact])
        self.assertEqual(self.validate([self.target]).reasons, {'signed_withdrawal': 1})
        self.assertFalse(self.validate([self.target]).accepted)

    def test_operational_domain_filter_removes_unsigned_record(self):
        result = self.validate([self.entries[3]])
        self.assertEqual(len(result.accepted), 0)
        self.assertEqual(sum(result.reasons.values()), 1)
        self.assertNotEqual(result.reasons, {'window_closed':1})

    def test_malformed_policy_does_not_cancel_prior_grants(self):
        self.load([])
        with self.assertRaises(Problem) as raised:
            self.load([{'kind':'allow','selector':'identifier'}],1)
        self.assertEqual(raised.exception.code, 'invalid_restrictions')
        with self.ledger.transaction() as tx:
            self.assertEqual(tx.edition('restrictions').generation, 1)

    def test_negation_removes_stale_copy(self):
        hidden = replace(self.target, lesson_notes='placeholder 银行大厅停用 formerly')
        query = replace(self.query, excluded=('银行大厅停用',))
        self.assertEqual(self.validate([hidden],query=query).reasons, {'excluded_phrase': 1})
