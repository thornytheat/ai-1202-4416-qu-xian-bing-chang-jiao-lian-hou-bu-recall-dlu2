from dataclasses import replace
import unittest

from rinkcoach.fixtures import load_scenario, load_settings
from rinkcoach.substitute_pool.contracts import SubstitutePoolEntry
from rinkcoach.coaching_rules.contracts import CoachingRulesDemand
from rinkcoach.lesson_requests.contracts import LessonRequestsInquiry
from rinkcoach.lesson_requests.service import token_values
from rinkcoach.attendance_history.contracts import AttendanceHistoryFeature
from rinkcoach.coach_search.contracts import CoachSearchMatch
from rinkcoach.standby_rotation.contracts import StandbyRotationCandidate, StandbyRotationDecisionInput
from rinkcoach.standby_rotation.selection import plan


class TestDecision(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings()
        scenario = load_scenario()
        rows = scenario['catalog']['changes'][:3]
        self.candidates = tuple(StandbyRotationCandidate(SubstitutePoolEntry.read(row), CoachSearchMatch(row['identifier'],(),0.17,0.85),
                                          AttendanceHistoryFeature(value,'live',0,None))
                                for row, value in zip(rows, (96, 92, 89)))
        first = scenario['query']
        terms = token_values('滑冰基础')
        self.view = StandbyRotationDecisionInput(LessonRequestsInquiry('滑冰基础', terms, (), (), (), (), {}), CoachingRulesDemand.read(first,'reader'),
                                  first['at'],first['limit'],first['subject'],first['request_id'],(),{})

    def decide(self, candidates=None, view=None):
        return plan(self.candidates if candidates is None else candidates, view or self.view, self.settings)

    def test_empty_candidates_have_typed_reason(self):
        self.assertEqual(self.decide(()).reasons, {'no_candidates':1})

    def test_online_business_outcome_from_measured_inputs(self):
        result = self.decide()
        self.assertEqual(result.status, 'cover_ready')
        self.assertTrue(result.lines)
        supplied = {item.roster_position:item.entry.class_places for item in self.candidates}
        self.assertTrue(all(0 < item.quantity <= supplied[item.candidate.roster_position] for item in result.lines))

    def test_optional_order_is_deterministic(self):
        result = self.decide()
        backwards = self.decide(tuple(reversed(self.candidates)))
        self.assertEqual(backwards, result)

    def test_display_budget_caps_recommendations(self):
        result = self.decide(view=replace(self.view,limit=1))
        self.assertLessEqual(len(result.lines),1)

    def test_domain_edge_changes_actual_recommendation(self):
        target = self.candidates[0].roster_position
        incident = {'item_id':target,'kind':'no_show','happened':self.view.at-1}
        held = self.decide(view=replace(self.view,events=(incident,)))
        self.assertNotIn(target,[line.candidate.roster_position for line in held.lines])
        self.assertEqual(held.reasons['cooling_down'],1)

    def test_explanation_tracks_the_returned_items(self):
        result = self.decide()
        documents = result.describe()['items']
        observed = {item.roster_position:item.feature.value for item in self.candidates}
        for item in documents:
            self.assertEqual(item['signals']['value'], observed[item['identifier']])
            self.assertTrue(item['reason'])
