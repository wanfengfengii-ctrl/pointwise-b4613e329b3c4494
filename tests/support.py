import socket
import tempfile
import unittest
from contextlib import ExitStack, contextmanager
from pathlib import Path
from threading import Event, Lock, Thread

from meet.service import serve_results
from start.service import serve_start
from swimcore import JsonHandler, LocalServer, Problem, request_json


@contextmanager
def running(server):
    with server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        thread.start()
        try:
            yield server.server_address
        finally:
            server.shutdown()
            thread.join()


class DeliveryPause:
    def __init__(self):
        self.arrived = Event()
        self.released = Event()
        self.payload = None


class RelayHandler(JsonHandler):
    def dispatch(self, operation, body):
        relay = self.server
        with relay.lock:
            pause = relay.pauses.pop(operation, None)
            self.drop_reply = operation in relay.drops
            relay.drops.discard(operation)
        if pause is not None:
            pause.payload = body
            pause.arrived.set()
            if not pause.released.wait(4):
                raise Problem(504, 'test_delivery_pause_expired')
        result = request_json(relay.peer, operation, body)
        return result

    def send_json(self, status, value):
        if getattr(self, 'drop_reply', False) and status == 200:
            self.connection.shutdown(socket.SHUT_RDWR)
            self.close_connection = True
            return
        super().send_json(status, value)


class MeetHarness:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.site_jobs = ExitStack()
        self.results_jobs = ExitStack()

    def open(self):
        self.site_address = self.site_jobs.enter_context(running(serve_start(self.directory / 'site.sqlite')))
        self.relay = LocalServer(RelayHandler, peer=self.site_address)
        self.relay.lock = Lock()
        self.relay.drops = set()
        self.relay.pauses = {}
        self.relay_address = self.site_jobs.enter_context(running(self.relay))
        self.results_address = self.results_jobs.enter_context(running(
            serve_results(self.directory / 'results.sqlite', self.relay_address)))

    def close(self):
        self.stop_results()
        self.site_jobs.close()

    def stop_results(self):
        self.results_jobs.close()

    def restart(self):
        self.close()
        self.open()

    def result(self, operation, **body):
        return request_json(self.results_address, operation, body)

    def site(self, operation, **body):
        return request_json(self.site_address, operation, body)

    def via_relay(self, operation, **body):
        return request_json(self.relay_address, operation, body)

    def drop_next_reply(self, operation):
        with self.relay.lock:
            self.relay.drops.add(operation)

    def pause_next_delivery(self, operation):
        pause = DeliveryPause()
        with self.relay.lock:
            self.relay.pauses[operation] = pause
        return pause


def swimmers(card_or_run):
    return [lane['competitor'] for lane in card_or_run['lanes']]


def ordered_swimmers(ranking):
    return [entry['competitor'] for entry in ranking['rows']]


ENTRIES = [{'attempt': attempt, 'competitor': swimmer} for attempt, swimmer in enumerate('ABCDE', 1)]
PRELIM_TIMES = (30000, 30000, 32000, 33000, 34000)


class MeetCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.meet = MeetHarness(directory.name)
        self.addCleanup(self.meet.close)
        self.meet.open()

    def setup_project(self, project='P', capacity=2, entries=None):
        return self.meet.result('setup', project=project, capacity=capacity,
                                entries=ENTRIES if entries is None else entries)

    def reading(self, attempt, ms, project='P', reading=None):
        return self.meet.result('prelim_read', project=project, reading=reading or f'T{attempt}',
                                attempt=attempt, state='timed' if ms is not None else 'absent', ms=ms)

    def seed(self, project='P', times=PRELIM_TIMES):
        self.setup_project(project)
        for attempt, ms in enumerate(times, 1):
            self.reading(attempt, ms, project)
        return self.meet.result('publish', project=project, batch='V1')

    def card(self, group, project='P'):
        return self.meet.site('current_card', project=project, group=group)

    def launch(self, group, request=None, card=None, project='P', relay=False):
        connection = self.meet.via_relay if relay else self.meet.site
        return connection('launch', project=project, group=group,
                          card=card or self.card(group, project)['card'], request=request or f'L{group}')

    def correction(self, number='R1', competitor='E', ms=29000, project='P'):
        return self.meet.result('correct', project=project, correction=number, competitor=competitor, ms=ms)

    def finish(self, run, lane, ms):
        return self.meet.result('finish', run_id=run['run_id'], lane=lane,
                                state='finished' if ms is not None else 'dnf', ms=ms)

    def complete(self, *runs):
        for run in runs:
            for entry in run['lanes']:
                self.finish(run, entry['lane'], 30000 + entry['lane'])

    def assert_problem(self, status, code, call, *args, **kwargs):
        with self.assertRaises(Problem) as caught:
            call(*args, **kwargs)
        self.assertEqual((status, code), (caught.exception.status, caught.exception.code))
        return caught.exception.details
