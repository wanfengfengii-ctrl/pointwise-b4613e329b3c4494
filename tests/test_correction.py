from concurrent.futures import ThreadPoolExecutor

from tests.support import MeetCase, ordered_swimmers, swimmers


class CorrectionTests(MeetCase):
    def lose_first_launch_reply(self):
        card = self.card(1)['card']
        self.meet.drop_next_reply('launch')
        self.assert_problem(503, 'peer_unavailable', self.launch, 1, card=card, relay=True)
        return card

    def test_started_heat_keeps_lanes(self):
        self.seed()
        first_card = self.lose_first_launch_reply()
        history = self.correction('HISTORY', 'B', 33500)
        self.assertEqual(list('ACDBE'), ordered_swimmers(history['official']))
        self.assertEqual(list('CD'), swimmers(self.card(2)))
        revised = self.correction()
        self.assertEqual(list('EACDB'), ordered_swimmers(revised['official']))
        first = self.launch(1, card=first_card)
        second = self.launch(2)
        self.assertEqual(list('AB'), swimmers(first))
        self.assertEqual([1, 2], [lane['lane'] for lane in first['lanes']])
        self.assertEqual(list('EC'), swimmers(second))
        self.assertEqual([list('AB'), list('EC')], [swimmers(card) for card in revised['installation']['cards']])
        self.complete(first, second)
        bound_book = self.meet.result('close', project='P', book='BOOK')
        self.assertEqual([first['run_id'], second['run_id']], [heat['run_id'] for heat in bound_book['heats']])
        self.assertEqual([list('AB'), list('EC')], [swimmers(heat) for heat in bound_book['heats']])

    def test_single_correction(self):
        self.seed()
        first_card = self.lose_first_launch_reply()
        revised = self.correction()
        self.assertEqual(list('EABCD'), ordered_swimmers(revised['official']))
        self.assertEqual({'batch': 'V1', 'readings': ['T5'], 'correction': 'R1'},
                         revised['official']['rows'][0]['evidence'])
        self.assertEqual(list('AB'), swimmers(self.launch(1, card=first_card)))
        self.assertEqual(list('EC'), swimmers(self.card(2)))
        self.assertEqual(list('EC'), swimmers(self.launch(2)))

    def test_launch_during_delivery(self):
        self.seed()
        second_card = self.card(2)['card']
        pause = self.meet.pause_next_delivery('install_correction')
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(self.correction)
            try:
                self.assertTrue(pause.arrived.wait(3), 'missing installation delivery')
                self.assertEqual('correction:R1', pause.payload['installation'])
                status = self.meet.result('status', project='P', correction='R1')
                self.assertEqual('pending', status['correction']['state'])
                self.assertEqual(list('EABCD'), ordered_swimmers(status['official']))
                second = self.launch(2, card=second_card)
            finally:
                pause.released.set()
            revised = future.result(timeout=6)
        self.assertEqual(list('CD'), swimmers(second))
        self.assertEqual(second, self.launch(2, card=second_card))
        self.assertEqual(list('EA'), swimmers(self.card(1)))
        self.assertEqual([list('EA'), list('CD')], [swimmers(card) for card in revised['installation']['cards']])
        self.assertEqual([{'group': 2, 'run_id': second['run_id']}], revised['installation']['retained_runs'])
        first = self.launch(1)
        self.complete(first, second)
        self.assertEqual([2, 1], [heat['group'] for heat in self.meet.result('close', project='P', book='B')['heats']])

    def test_install_before_launch(self):
        issued = self.seed(times=(30000, 35000, 32000, 33000, 34000))
        self.assertEqual(list('ACDEB'), ordered_swimmers(issued['official']))
        old = self.card(1)
        revised = self.correction()
        self.assertEqual(list('EACDB'), ordered_swimmers(revised['official']))
        self.assertEqual([list('EA'), list('CD')], [swimmers(card) for card in revised['installation']['cards']])
        self.assert_problem(409, 'card_not_current', self.launch, 1, request='L1', card=old['card'])
        self.assert_problem(404, 'unknown_launch_request', self.meet.site, 'launch_receipt', project='P', request='L1')
        first = self.launch(1, request='L1')
        self.assertEqual(list('EA'), swimmers(first))
        self.assertEqual(first, self.launch(1, request='L1'))

    def test_applied_receipt(self):
        self.seed()
        first_card = self.lose_first_launch_reply()
        revised = self.correction()
        outcome = self.meet.site('installation', project='P', installation='correction:R1')
        self.assertEqual(list('EC'), swimmers(outcome['cards'][1]))
        self.assertEqual(first_card, outcome['cards'][0]['card'])
        self.assertEqual(outcome, revised['installation'])
        self.assertEqual(outcome['cards'][1], self.card(2))
        status = self.meet.result('status', project='P', correction='R1')
        self.assertEqual(revised, status['correction'])
        self.assertEqual(outcome, status['confirmed_installation'])

    def test_lost_install_reply(self):
        initial = self.seed()
        old_card = self.lose_first_launch_reply()
        original_run = self.meet.site('launch_receipt', project='P', request='L1')
        self.meet.drop_next_reply('install_correction')
        pending = self.correction()
        self.assertEqual('pending', pending['state'])
        self.assertNotIn('installation', pending)
        status = self.meet.result('status', project='P', correction='R1')
        self.assertEqual(pending, status['correction'])
        self.assertEqual(initial['installation'], status['confirmed_installation'])
        self.assertEqual(list('EABCD'), ordered_swimmers(status['official']))
        self.assert_problem(409, 'correction_conflict', self.correction, ms=28000)
        self.assert_problem(409, 'previous_correction_pending', self.correction, number='R2')
        self.assert_problem(404, 'unknown_correction', self.meet.result, 'status', project='P', correction='missing')
        unrelated = self.seed(project='OTHER')
        self.assertEqual(list('AB'), swimmers(unrelated['installation']['cards'][0]))
        self.assertEqual(list('AB'), swimmers(self.launch(1, project='OTHER')))
        installed = self.meet.site('installation', project='P', installation='correction:R1')
        remaining_run = self.launch(2)
        self.assertEqual(list('EC'), swimmers(remaining_run))
        self.meet.restart()
        self.assertEqual(pending, self.meet.result('status', project='P', correction='R1')['correction'])
        self.assertEqual(installed, self.meet.site('installation', project='P', installation='correction:R1'))
        recovered = self.correction()
        self.assertEqual('confirmed', recovered['state'])
        self.assertEqual(installed, recovered['installation'])
        self.assertEqual(recovered, self.correction())
        self.assert_problem(409, 'correction_conflict', self.correction, ms=28000)
        self.assertEqual(original_run, self.launch(1, card=old_card))
        self.assertEqual(remaining_run, self.launch(2))
        later = self.correction('R2', 'D', 28000)
        self.assertEqual(list('DEABC'), ordered_swimmers(later['official']))
        self.assertEqual(installed, self.correction()['installation'])
        self.assertEqual(later['installation'], self.meet.result('status', project='P')['confirmed_installation'])
        self.complete(original_run, remaining_run)
        self.assertEqual([list('AB'), list('EC')], [swimmers(heat) for heat in
                         self.meet.result('close', project='P', book='B')['heats']])
