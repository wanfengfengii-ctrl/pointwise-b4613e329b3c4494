from tests.support import ENTRIES, PRELIM_TIMES, MeetCase, ordered_swimmers, swimmers


class PrelimTests(MeetCase):
    def test_seed_tied_times(self):
        result = self.seed()
        self.assertEqual('confirmed', result['state'])
        self.assertEqual(list('ABCDE'), ordered_swimmers(result['official']))
        self.assertEqual([list('AB'), list('CD')], [swimmers(card) for card in result['installation']['cards']])
        self.assertEqual({'batch': 'V1', 'readings': ['T1']}, result['official']['rows'][0]['evidence'])
        self.assertEqual(result, self.meet.result('publish', project='P', batch='V1'))

    def test_setup_replay(self):
        original = self.setup_project()
        first = self.reading(1, 31000)
        self.assertEqual(original, self.setup_project(entries=list(reversed(ENTRIES))))
        conflicting = [dict(entry) for entry in ENTRIES]
        conflicting[0]['attempt'], conflicting[1]['attempt'] = 2, 1
        self.assert_problem(409, 'configuration_conflict', self.setup_project, entries=conflicting)
        self.assertEqual(original, self.meet.result('event', project='P'))
        self.assertEqual(first, self.meet.result('reading', project='P', reading='T1'))
        for attempt, ms in enumerate(PRELIM_TIMES[1:], 2):
            self.reading(attempt, ms)
        result = self.meet.result('publish', project='P', batch='V1')
        self.assertEqual(list('BACDE'), ordered_swimmers(result['official']))
        self.assertEqual(['T1'], result['official']['rows'][1]['evidence']['readings'])
        self.assertEqual(list('BA'), swimmers(self.card(1)))

    def test_tie_input_order(self):
        self.setup_project()
        for attempt in (2, 1, 5, 4, 3):
            self.reading(attempt, PRELIM_TIMES[attempt - 1])
        result = self.meet.result('publish', project='P', batch='V1')
        self.assertEqual(list('ABCDE'), ordered_swimmers(result['official']))
        self.assertEqual(['T1', 'T2'], [row['evidence']['readings'][0] for row in result['official']['rows'][:2]])
        self.assertEqual(list('AB'), swimmers(self.card(1)))

    def test_missing_reading(self):
        self.setup_project()
        for attempt, ms in enumerate(PRELIM_TIMES[:4], 1):
            self.reading(attempt, ms)
        self.assertEqual([5], self.assert_problem(409, 'missing_prelim_evidence', self.meet.result,
                                                  'publish', project='P', batch='V1'))
        status = self.meet.result('status', project='P')
        self.assertIsNone(status['official'])
        self.assertIsNone(status['confirmed_installation'])
        self.assert_problem(404, 'unknown_start_group', self.card, 1)
        self.reading(5, None)
        batch = self.meet.result('verify', project='P', batch='V1')
        self.assertEqual({'attempt': 5, 'competitor': 'E', 'state': 'absent', 'ms': None, 'readings': ['T5']},
                         batch['attempts'][-1])
        result = self.meet.result('publish', project='P', batch='V1')
        self.assertEqual(list('ABCD'), ordered_swimmers(result['official']))
        self.assertEqual(list('CD'), swimmers(self.card(2)))

    def test_duplicate_does_not_cover(self):
        self.setup_project()
        for attempt, ms in enumerate(PRELIM_TIMES[:4], 1):
            self.reading(attempt, ms)
        duplicate = self.reading(3, 32000, reading='T3-copy')
        self.assertEqual(duplicate, self.reading(3, 32000, reading='T3-copy'))
        self.assert_problem(409, 'reading_conflict', self.reading, 3, 32001, reading='T3-copy')
        self.assert_problem(409, 'attempt_mark_conflict', self.reading, 3, 32001, reading='T3-new')
        self.assert_problem(409, 'missing_prelim_evidence', self.meet.result, 'publish', project='P', batch='V1')
        self.reading(5, None)
        result = self.meet.result('publish', project='P', batch='V1')
        c = result['official']['rows'][2]
        self.assertEqual('C', c['competitor'])
        self.assertEqual(['T3', 'T3-copy'], c['evidence']['readings'])
        self.reading(3, 32000, reading='T3-later')
        self.assertEqual(result, self.meet.result('publish', project='P', batch='V1'))

    def test_complete_evidence_with_too_few_swimmers(self):
        self.setup_project()
        for attempt, ms in enumerate((30000, 30001, 32000, None, None), 1):
            self.reading(attempt, ms)
        self.meet.result('verify', project='P', batch='V1')
        self.assertEqual({'qualified': 3, 'required': 4}, self.assert_problem(
            409, 'insufficient_eligible_swimmers', self.meet.result, 'publish', project='P', batch='V1'))
        self.assertIsNone(self.meet.result('status', project='P')['official'])
        self.assert_problem(404, 'unknown_start_group', self.card, 2)
