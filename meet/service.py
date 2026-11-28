import argparse
from dataclasses import asdict

from close import finishes, receipts
from close.finishes import record_finish
from close.program import close_event
from close.receipts import get_frozen_book
from meet import events, heats
from meet.events import get_event, setup_event
from qualification import dispatch, install_receipts, ranking, revisions
from qualification.dispatch import publish_initial
from qualification.revisions import get_qualification_status, request_correction
from swimcore import JsonHandler, LocalServer, Problem, fields, identifier, initialize, store
from timing import prelim_results, readings
from timing.prelim_results import verify_prelim_batch
from timing.readings import get_prelim_reading, record_prelim_reading


def initialize_results_store(database):
    initialize(database, events.SCHEMA, heats.SCHEMA, readings.SCHEMA, prelim_results.SCHEMA,
               ranking.SCHEMA, dispatch.SCHEMA, install_receipts.SCHEMA, revisions.SCHEMA,
               finishes.SCHEMA, receipts.SCHEMA)


class ResultsHandler(JsonHandler):
    def dispatch(self, operation, body):
        database, peer = self.server.database, self.server.peer
        if operation == 'finish':
            fields(body, ('run_id', 'lane', 'state'), ('ms',))
            return asdict(record_finish(database, peer, **body))
        if operation in ('setup', 'prelim_read', 'verify'):
            with store(database, write=True) as db:
                return self.write_operation(db, operation, body)
        if operation not in ('publish', 'correct', 'close', 'status', 'event', 'reading', 'book'):
            raise Problem(404, 'unknown_operation', operation)
        project = identifier(body.get('project'), 'project')
        if operation == 'publish':
            fields(body, ('project', 'batch'))
            return publish_initial(database, peer, project, body['batch'])
        if operation == 'correct':
            fields(body, ('project', 'correction', 'competitor', 'ms'))
            return request_correction(database, peer, **body)
        if operation == 'close':
            fields(body, ('project', 'book'))
            return close_event(database, peer, project, body['book'])
        with store(database) as db:
            return self.read_operation(db, operation, project, body)

    def write_operation(self, db, operation, body):
        if operation == 'setup':
            fields(body, ('project', 'capacity', 'entries'))
            return setup_event(db, **body).payload()
        project = identifier(body.get('project'), 'project')
        if operation == 'prelim_read':
            fields(body, ('project', 'reading', 'attempt', 'state'), ('ms',))
            return record_prelim_reading(db, **body)
        fields(body, ('project', 'batch'))
        return asdict(verify_prelim_batch(db, project, body['batch']))

    def read_operation(self, db, operation, project, body):
        if operation == 'status':
            fields(body, ('project',), ('correction',))
            correction = identifier(body['correction'], 'correction') if 'correction' in body else None
            return get_qualification_status(db, project, correction)
        if operation == 'event':
            fields(body, ('project',))
            return get_event(db, project).payload()
        if operation == 'reading':
            fields(body, ('project', 'reading'))
            return get_prelim_reading(db, project, identifier(body['reading'], 'reading'))
        fields(body, ('project', 'book'))
        book = identifier(body['book'], 'book')
        snapshot = get_frozen_book(db, project, book)
        if snapshot is None:
            raise Problem(404, 'unknown_book', book)
        return snapshot


def serve_results(database, peer, port=0):
    initialize_results_store(database)
    return LocalServer(ResultsHandler, port, database=database, peer=peer)


def main():
    parser = argparse.ArgumentParser(description='Run the local meet results service')
    parser.add_argument('database')
    parser.add_argument('--port', type=int, default=8010)
    parser.add_argument('--site-port', type=int, default=8011)
    args = parser.parse_args()
    with serve_results(args.database, ('127.0.0.1', args.site_port), args.port) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
