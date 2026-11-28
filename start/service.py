import argparse
from dataclasses import asdict

from start import cards, evidence, installation, watches
from start.cards import get_current_card
from start.evidence import find_launch_receipt, get_run, list_runs_in_start_order
from start.installation import get_installation_outcome, install_correction, install_initial_cards
from start.launch import launch_heat
from start.watches import (
    read_run_offsets, read_signature, sign_watch_offsets,
)
from swimcore import JsonHandler, LocalServer, Problem, fields, identifier, initialize, positive_int, store, text


def initialize_start_store(database):
    initialize(database, cards.SCHEMA, evidence.SCHEMA, installation.SCHEMA, watches.SCHEMA)


class StartHandler(JsonHandler):
    def dispatch(self, operation, body):
        if operation in ('install_initial', 'install_correction', 'launch', 'sign_offsets'):
            with store(self.server.database, write=True) as db:
                if operation == 'install_initial':
                    return install_initial_cards(db, body)
                if operation == 'install_correction':
                    return install_correction(db, body)
                if operation == 'sign_offsets':
                    fields(body, ('project', 'run_id', 'signature', 'offsets'))
                    return sign_watch_offsets(db, body['project'], body['run_id'],
                                              body['signature'], body['offsets'])
                fields(body, ('project', 'group', 'card', 'request'), ('lane_watches',))
                project = identifier(body['project'], 'project')
                return asdict(launch_heat(db, project, body['group'], body['card'], body['request'],
                                          body.get('lane_watches')))
        with store(self.server.database) as db:
            return self.read_operation(db, operation, body)

    def read_operation(self, db, operation, body):
        if operation == 'run':
            fields(body, ('run_id',))
            return asdict(get_run(db, text(body['run_id'], 'run_id')))
        if operation not in ('current_card', 'installation', 'launch_receipt', 'runs',
                             'run_offsets', 'signature'):
            raise Problem(404, 'unknown_operation', operation)
        project = identifier(body.get('project'), 'project')
        if operation == 'current_card':
            fields(body, ('project', 'group'))
            return asdict(get_current_card(db, project, positive_int(body['group'], 'group')))
        if operation == 'installation':
            fields(body, ('project', 'installation'))
            return get_installation_outcome(db, project, text(body['installation'], 'installation'))
        if operation == 'launch_receipt':
            fields(body, ('project', 'request'))
            request = identifier(body['request'], 'request')
            run = find_launch_receipt(db, project, request)
            if run is None:
                raise Problem(404, 'unknown_launch_request', request)
            return asdict(run)
        if operation == 'run_offsets':
            fields(body, ('project', 'run_id'))
            return read_run_offsets(db, project, text(body['run_id'], 'run_id'))
        if operation == 'signature':
            fields(body, ('project', 'signature'))
            return read_signature(db, project, identifier(body['signature'], 'signature'))
        fields(body, ('project',))
        return {'project': project, 'runs': [asdict(run) for run in list_runs_in_start_order(db, project)]}



def serve_start(database, port=0):
    initialize_start_store(database)
    return LocalServer(StartHandler, port, database=database)


def main():
    parser = argparse.ArgumentParser(description='Run the local starter service')
    parser.add_argument('database')
    parser.add_argument('--port', type=int, default=8011)
    args = parser.parse_args()
    with serve_start(args.database, args.port) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
