from concurrent.futures import ThreadPoolExecutor

from swimcore import Problem
from tests.support import MeetCase, ordered_swimmers, swimmers


class StartTests(MeetCase):
    def test_offline_launch(self):
        self.seed()
        card = self.card(1)
        self.meet.stop_results()
        run = self.launch(1, card=card['card'])
        self.assertEqual(list('AB'), swimmers(run))
        self.assertEqual(1, run['start_order'])
        self.assertEqual(run, self.launch(1, card=card['card']))
        self.assertEqual(run, self.meet.site('launch_receipt', project='P', request='L1'))
        self.assertEqual(run, self.meet.site('run', run_id=run['run_id']))
        self.assert_problem(409, 'launch_request_conflict', self.launch, 2, request='L1')
        self.assert_problem(409, 'heat_already_started', self.launch, 1, request='late')

    def test_two_requests_for_one_first_launch(self):
        self.seed()
        card = self.card(1)['card']
        with ThreadPoolExecutor(max_workers=2) as executor:
            requests = [executor.submit(self.launch, 1, request=number, card=card) for number in ('X', 'Y')]
            results = []
            conflicts = []
            for future in requests:
                try:
                    results.append(future.result(timeout=6))
                except Problem as error:
                    conflicts.append((error.status, error.code))
        self.assertEqual([(409, 'heat_already_started')], conflicts)
        self.assertEqual(1, len(results))
        self.assertEqual(results, self.meet.site('runs', project='P')['runs'])
        self.assertEqual(list('AB'), swimmers(results[0]))

    def test_initial_install_reply_is_required(self):
        self.meet.drop_next_reply('install_initial')
        pending = self.seed()
        self.assertEqual('pending', pending['state'])
        self.assertNotIn('installation', pending)
        self.assertIsNone(self.meet.result('status', project='P')['official'])
        applied = self.meet.site('installation', project='P', installation='initial')
        self.assertEqual(list('AB'), swimmers(self.card(1)))
        self.meet.restart()
        published = self.meet.result('publish', project='P', batch='V1')
        self.assertEqual(list('ABCDE'), ordered_swimmers(published['official']))
        self.assertEqual(applied, published['installation'])
