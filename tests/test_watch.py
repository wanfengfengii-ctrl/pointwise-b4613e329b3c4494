from tests.support import MeetCase, swimmers

SIX = [{'attempt': attempt, 'competitor': name} for attempt, name in enumerate('ABCDEF', 1)]


class WatchTests(MeetCase):
    def setup_six(self, times=(30000, 30000, 32000, 33000, 34000, 35000)):
        self.setup_project(capacity=3, entries=SIX)
        for attempt, ms in enumerate(times, 1):
            self.reading(attempt, ms)
        return self.meet.result('publish', project='P', batch='V1')

    def launch_watch(self, group, watches, request=None):
        return self.meet.site('launch', project='P', group=group,
                              card=self.card(group)['card'], request=request or f'L{group}',
                              lane_watches=watches)

    def sign(self, run, signature, offsets):
        return self.meet.site('sign_offsets', project='P', run_id=run['run_id'],
                              signature=signature, offsets=offsets)

    def three_lane_watches(self):
        return [{'lane': 1, 'watch': 'W1'}, {'lane': 2, 'watch': 'W1'},
                {'lane': 3, 'watch': 'W2'}]

    def run_mixed(self):
        """Group 1 uses per-watch offsets, group 2 keeps exact times."""
        self.setup_six()
        first = self.launch_watch(1, self.three_lane_watches())
        second = self.launch(2)
        for lane, ms in ((1, 10000), (2, 10000), (3, 10500)):
            self.finish(first, lane, ms)
        self.complete(second)
        return first, second

    def test_joint_watch_pair_third_never_second(self):
        first, _ = self.run_mixed()
        self.sign(first, 'S1', [{'watch': 'W1', 'low': 0, 'high': 800},
                                {'watch': 'W2', 'low': 0, 'high': 0}])
        book = self.meet.result('close', project='P', book='B')
        heat = next(item for item in book['heats'] if item['group'] == 1)
        self.assertEqual('watch_offsets', heat['timing'])
        lanes = {lane['competitor']: lane for lane in heat['lanes']}
        self.assertEqual(list('ABC'), [lane['competitor'] for lane in heat['lanes']])
        # A and B share W1, so they always tie each other and move together.
        self.assertEqual([1, 2], lanes['A']['places'])
        self.assertEqual([1, 2], lanes['B']['places'])
        self.assertNotIn(2, lanes['C']['places'])
        self.assertEqual([1, 3], lanes['C']['places'])
        self.assertIsNone(lanes['A']['place'])
        self.assertIsNone(lanes['C']['place'])
        # Raw readings and watch usage are frozen on the heat.
        self.assertEqual([10000, 10000, 10500], [lane['ms'] for lane in heat['lanes']])
        self.assertEqual(['W1', 'W1', 'W2'], [lane['watch'] for lane in heat['lanes']])
        self.assertEqual([{'lane': 1, 'watch': 'W1'}, {'lane': 2, 'watch': 'W1'},
                          {'lane': 3, 'watch': 'W2'}], heat['lane_watches'])
        self.assertEqual({'watch': 'W1', 'low': 0, 'high': 800, 'signature': 'S1'},
                         heat['offsets'][0])
        # Ordinary group stayed on exact times.
        exact = next(item for item in book['heats'] if item['group'] == 2)
        self.assertNotIn('timing', exact)
        self.assertEqual([1, 2, 3], [lane['place'] for lane in exact['lanes']])
        self.assertEqual(['D', 'E', 'F'], swimmers(exact))

    def test_single_bound_gives_definite_place(self):
        first, _ = self.run_mixed()
        self.sign(first, 'S1', [{'watch': 'W1', 'low': 0, 'high': 0},
                                {'watch': 'W2', 'low': -2000, 'high': -2000}])
        book = self.meet.result('close', project='P', book='B')
        heat = next(item for item in book['heats'] if item['group'] == 1)
        self.assertEqual([2, 2, 1], [lane['place'] for lane in heat['lanes']])
        self.assertEqual([[2], [2], [1]], [lane['places'] for lane in heat['lanes']])

    def test_missing_signature_blocks_then_remedy(self):
        first, _ = self.run_mixed()
        details = self.assert_problem(409, 'incomplete_final_results', self.meet.result,
                                      'close', project='P', book='B')
        self.assertEqual([{'run_id': first['run_id'], 'lane': 1, 'watch': 'W1'},
                          {'run_id': first['run_id'], 'lane': 2, 'watch': 'W1'},
                          {'run_id': first['run_id'], 'lane': 3, 'watch': 'W2'}],
                         details['missing_signatures'])
        self.assert_problem(404, 'unknown_book', self.meet.result, 'book', project='P', book='B')
        # Partial remedy: signing one watch keeps the other lane waiting.
        self.sign(first, 'S1', [{'watch': 'W1', 'low': 0, 'high': 800}])
        details = self.assert_problem(409, 'incomplete_final_results', self.meet.result,
                                      'close', project='P', book='B')
        self.assertEqual([{'run_id': first['run_id'], 'lane': 3, 'watch': 'W2'}],
                         details['missing_signatures'])
        self.sign(first, 'S2', [{'watch': 'W2', 'low': 0, 'high': 0}])
        book = self.meet.result('close', project='P', book='B')
        self.assertEqual(2, len(book['heats']))

    def test_dnf_lane_needs_no_signature(self):
        self.setup_six()
        first = self.launch_watch(1, self.three_lane_watches())
        second = self.launch(2)
        self.finish(first, 1, 10000)
        self.finish(first, 2, 10000)
        self.finish(first, 3, None)
        self.complete(second)
        self.sign(first, 'S1', [{'watch': 'W1', 'low': 0, 'high': 100}])
        book = self.meet.result('close', project='P', book='B')
        heat = next(item for item in book['heats'] if item['group'] == 1)
        retired = heat['lanes'][2]
        self.assertEqual(('dnf', None, None, []),
                         (retired['state'], retired['ms'], retired['place'], retired['places']))

    def test_wrong_binding_rejected(self):
        self.setup_six()
        first = self.launch_watch(1, self.three_lane_watches())
        second = self.launch(2)
        self.assert_problem(409, 'unknown_run_watch', self.sign, first, 'S1',
                            [{'watch': 'W9', 'low': 0, 'high': 0}])
        self.sign(first, 'S1', [{'watch': 'W1', 'low': 0, 'high': 100}])
        # Same signature on a different run must be refused.
        self.assert_problem(409, 'signature_cross_run', self.sign, second, 'S1',
                            [{'watch': 'W1', 'low': 0, 'high': 100}])
        self.assert_problem(409, 'signature_conflict', self.sign, first, 'S1',
                            [{'watch': 'W1', 'low': 0, 'high': 200}])
        self.assert_problem(409, 'watch_already_signed', self.sign, first, 'S2',
                            [{'watch': 'W1', 'low': 0, 'high': 100}])
        self.assert_problem(404, 'unknown_run', self.sign,
                            {'run_id': 'missing'}, 'S9', [{'watch': 'W1', 'low': 0, 'high': 0}])

    def test_launch_binding_validation(self):
        self.setup_six()
        card = self.card(1)['card']
        self.assert_problem(400, 'lane_watch_coverage', self.meet.site, 'launch', project='P',
                            group=1, card=card, request='X1',
                            lane_watches=[{'lane': 1, 'watch': 'W1'}])
        self.assert_problem(400, 'duplicate_lane_watch', self.meet.site, 'launch', project='P',
                            group=1, card=card, request='X2',
                            lane_watches=[{'lane': 1, 'watch': 'W1'},
                                          {'lane': 1, 'watch': 'W2'},
                                          {'lane': 2, 'watch': 'W3'}])
        self.assert_problem(400, 'invalid_offset_interval', self.meet.site, 'sign_offsets',
                            project='P', run_id='nope', signature='S', offsets=[
                                {'watch': 'W1', 'low': 5, 'high': 4}])

    def test_four_watches_per_run_cap(self):
        entries = [{'attempt': attempt, 'competitor': f'S{attempt}'} for attempt in range(1, 11)]
        self.setup_project(capacity=5, entries=entries)
        for attempt in range(1, 11):
            self.reading(attempt, 30000 + attempt)
        self.meet.result('publish', project='P', batch='V1')
        card = self.card(1)['card']
        five = [{'lane': lane, 'watch': f'W{lane}'} for lane in range(1, 6)]
        self.assert_problem(400, 'too_many_run_watches', self.meet.site, 'launch', project='P',
                            group=1, card=card, request='X', lane_watches=five)
        four = [{'lane': 1, 'watch': 'W1'}, {'lane': 2, 'watch': 'W1'},
                {'lane': 3, 'watch': 'W1'}, {'lane': 4, 'watch': 'W1'},
                {'lane': 5, 'watch': 'W2'}]
        run = self.meet.site('launch', project='P', group=1, card=card, request='Y',
                             lane_watches=four)
        self.assertEqual(5, len(run['lane_watches']))

    def test_restart_replays_frozen_book_and_signature(self):
        first, _ = self.run_mixed()
        receipt = self.sign(first, 'S1', [{'watch': 'W1', 'low': 0, 'high': 800},
                                         {'watch': 'W2', 'low': 0, 'high': 0}])
        self.assertEqual(receipt, self.sign(first, 'S1', [{'watch': 'W1', 'low': 0, 'high': 800},
                                                         {'watch': 'W2', 'low': 0, 'high': 0}]))
        book = self.meet.result('close', project='P', book='B')
        self.meet.restart()
        self.assertEqual(receipt, self.meet.site('signature', project='P', signature='S1'))
        self.assertEqual(book, self.meet.result('book', project='P', book='B'))
        self.assertEqual(book, self.meet.result('close', project='P', book='B'))

    def test_run_receipt_carries_watch_plan(self):
        self.setup_six()
        first = self.launch_watch(1, self.three_lane_watches())
        expected = self.three_lane_watches()
        self.assertEqual(expected, first['lane_watches'])
        self.assertEqual(first, self.meet.site('launch_receipt', project='P', request='L1'))
        self.assertEqual(first, self.meet.site('run', run_id=first['run_id']))
        # Replaying the same request with the same binding is idempotent.
        self.assertEqual(first, self.launch_watch(1, self.three_lane_watches(), request='L1'))
        self.assert_problem(409, 'launch_request_conflict', self.meet.site, 'launch', project='P',
                            group=1, card=first['card'], request='L1',
                            lane_watches=[{'lane': 1, 'watch': 'W1'}, {'lane': 2, 'watch': 'W1'},
                                          {'lane': 3, 'watch': 'W1'}])

    def test_designation_is_per_run_not_group_order(self):
        self.setup_six()
        ordinary = self.launch(1)
        designated = self.meet.site('launch', project='P', group=2, card=self.card(2)['card'],
                                    request='L2', lane_watches=[
                                        {'lane': 1, 'watch': 'W1'}, {'lane': 2, 'watch': 'W1'},
                                        {'lane': 3, 'watch': 'W2'}])
        for lane, ms in ((1, 10000), (2, 10000), (3, 10500)):
            self.finish(designated, lane, ms)
        self.complete(ordinary)
        self.sign(designated, 'S1', [{'watch': 'W1', 'low': 0, 'high': 800},
                                     {'watch': 'W2', 'low': 0, 'high': 0}])
        book = self.meet.result('close', project='P', book='B')
        # Book still follows start order: group 1 (ordinary) first, group 2 (watch) second.
        self.assertEqual([1, 2], [heat['group'] for heat in book['heats']])
        self.assertNotIn('timing', book['heats'][0])
        self.assertEqual('watch_offsets', book['heats'][1]['timing'])
        self.assertEqual([[1, 2], [1, 2], [1, 3]],
                         [lane['places'] for lane in book['heats'][1]['lanes']])

    def test_same_watch_lanes_always_tie(self):
        self.setup_six()
        first = self.launch_watch(1, self.three_lane_watches())
        second = self.launch(2)
        # A and B share W1 and an equal raw reading, so they are inseparable.
        for lane, ms in ((1, 10000), (2, 10000), (3, 9000)):
            self.finish(first, lane, ms)
        self.complete(second)
        self.sign(first, 'S1', [{'watch': 'W1', 'low': -1500, 'high': 900},
                                {'watch': 'W2', 'low': 0, 'high': 0}])
        book = self.meet.result('close', project='P', book='B')
        heat = next(item for item in book['heats'] if item['group'] == 1)
        lanes = {lane['competitor']: lane for lane in heat['lanes']}
        self.assertEqual(lanes['A']['places'], lanes['B']['places'])
        self.assertEqual([1, 2], lanes['A']['places'])
        # C (W2, fastest raw) is first or third, never wedged between the tied pair.
        self.assertEqual([1, 3], lanes['C']['places'])

    def test_negative_offset_orders_definitely(self):
        self.setup_six()
        first = self.launch_watch(1, [{'lane': 1, 'watch': 'W1'}, {'lane': 2, 'watch': 'W2'},
                                      {'lane': 3, 'watch': 'W3'}])
        second = self.launch(2)
        for lane, ms in ((1, 1000), (2, 1000), (3, 1000)):
            self.finish(first, lane, ms)
        self.complete(second)
        self.sign(first, 'S1', [{'watch': 'W1', 'low': -100, 'high': -100},
                                {'watch': 'W2', 'low': 0, 'high': 0},
                                {'watch': 'W3', 'low': 50, 'high': 50}])
        book = self.meet.result('close', project='P', book='B')
        heat = next(item for item in book['heats'] if item['group'] == 1)
        self.assertEqual([[1], [2], [3]], [lane['places'] for lane in heat['lanes']])
        self.assertEqual([1, 2, 3], [lane['place'] for lane in heat['lanes']])
        self.assertEqual([-100, 0, 50], [item['low'] for item in heat['offsets']])

    def test_offsets_that_force_nonpositive_time_are_infeasible(self):
        self.setup_six()
        first = self.launch_watch(1, [{'lane': 1, 'watch': 'W1'}, {'lane': 2, 'watch': 'W2'},
                                      {'lane': 3, 'watch': 'W3'}])
        second = self.launch(2)
        for lane, ms in ((1, 5), (2, 1000), (3, 1000)):
            self.finish(first, lane, ms)
        self.complete(second)
        # W1's whole interval is below -5, so lane 1 can never reach a positive time.
        self.sign(first, 'S1', [{'watch': 'W1', 'low': -20, 'high': -10},
                                {'watch': 'W2', 'low': 0, 'high': 0},
                                {'watch': 'W3', 'low': 0, 'high': 0}])
        self.assert_problem(409, 'infeasible_finish_times', self.meet.result,
                            'close', project='P', book='B')
        # The book was not sealed; widen the interval to include a positive result.
        self.assert_problem(404, 'unknown_book', self.meet.result, 'book', project='P', book='B')

