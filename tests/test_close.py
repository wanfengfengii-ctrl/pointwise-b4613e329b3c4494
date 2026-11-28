from tests.support import MeetCase, swimmers


class CloseTests(MeetCase):
    def test_wrong_lane_rejected(self):
        self.seed()
        first, second = self.launch(1), self.launch(2)
        self.finish(first, 1, 30000)
        self.complete(second)
        self.assert_problem(409, 'lane_not_in_run', self.finish, first, 3, 29000)
        self.assertEqual({'missing_groups': [], 'missing_finishes': [{'run_id': first['run_id'], 'lane': 2}]},
                         self.assert_problem(409, 'incomplete_final_results', self.meet.result,
                                             'close', project='P', book='B'))
        self.assert_problem(404, 'unknown_book', self.meet.result, 'book', project='P', book='B')
        self.finish(first, 2, 31000)
        book = self.meet.result('close', project='P', book='B')
        self.assertEqual([1, 2], [lane['lane'] for lane in book['heats'][0]['lanes']])

    def test_unlaunched_card(self):
        self.seed()
        card = self.card(1)
        self.assert_problem(404, 'unknown_run', self.meet.result, 'finish', run_id=card['card'],
                            lane=1, state='finished', ms=30000)
        self.assertEqual({'missing_groups': [1, 2], 'missing_finishes': []}, self.assert_problem(
            409, 'incomplete_final_results', self.meet.result, 'close', project='P', book='B'))

    def test_rank_times(self):
        self.seed()
        first, second = self.launch(1), self.launch(2)
        slow = self.finish(first, 1, 32000)
        fast = self.finish(first, 2, 31000)
        self.assertEqual(slow, self.finish(first, 1, 32000))
        self.assert_problem(409, 'finish_mark_conflict', self.finish, first, 1, 31000)
        self.finish(second, 1, 33000)
        retired = self.finish(second, 2, None)
        book = self.meet.result('close', project='P', book='B')
        self.assertEqual([('A', 2, 32000, slow['finish_id']), ('B', 1, 31000, fast['finish_id'])],
                         [(lane['competitor'], lane['place'], lane['ms'], lane['finish_id'])
                          for lane in book['heats'][0]['lanes']])
        self.assertEqual({'run_id': second['run_id'], 'lane': 2, 'competitor': 'D', 'state': 'dnf',
                          'ms': None, 'place': None, 'finish_id': retired['finish_id']},
                         book['heats'][1]['lanes'][1])

    def test_reissue_frozen_book(self):
        self.seed()
        first, second = self.launch(1), self.launch(2)
        self.complete(first, second)
        original = self.meet.result('close', project='P', book='B')
        self.assertEqual([1, 2], [heat['group'] for heat in original['heats']])
        self.assertEqual([list('AB'), list('CD')], [swimmers(heat) for heat in original['heats']])
        self.meet.restart()
        self.assertEqual(original, self.meet.result('book', project='P', book='B'))
        self.assertEqual(original, self.meet.result('close', project='P', book='B'))
        self.assert_problem(409, 'event_already_closed', self.correction)

    def test_reverse_start_order(self):
        self.seed()
        second, first = self.launch(2), self.launch(1)
        self.complete(first, second)
        original = self.meet.result('close', project='P', book='B')
        self.assertEqual([2, 1], [heat['group'] for heat in original['heats']])
        self.assertEqual([1, 2], [heat['start_order'] for heat in original['heats']])
        self.assertEqual([second['run_id'], first['run_id']], [heat['run_id'] for heat in original['heats']])
        self.meet.restart()
        self.assertEqual(original, self.meet.result('book', project='P', book='B'))

    def test_equal_final_times_share_place(self):
        entries = [{'competitor': name, 'attempt': attempt} for attempt, name in enumerate('ABCDEF', 1)]
        self.setup_project(capacity=3, entries=entries)
        for attempt in range(1, 7):
            self.reading(attempt, 30000 + attempt)
        self.meet.result('publish', project='P', batch='V1')
        first, second = self.launch(1), self.launch(2)
        for lane, ms in enumerate((31000, 30000, 30000), 1):
            self.finish(first, lane, ms)
        self.complete(second)
        book = self.meet.result('close', project='P', book='B')
        self.assertEqual([3, 1, 1], [lane['place'] for lane in book['heats'][0]['lanes']])
