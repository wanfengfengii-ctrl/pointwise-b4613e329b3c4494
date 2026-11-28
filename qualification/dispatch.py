import json

from meet.events import get_event
from qualification.install_receipts import read_install_confirmation, record_install_confirmation
from qualification.ranking import rank_prelim, read_official_ranking, save_ranking_version
from qualification.seeding import seed_initial_cards
from swimcore import Problem, dump, identifier, request_json, store
from timing.prelim_results import get_verified_batch, verify_prelim_batch


SCHEMA = '''
CREATE TABLE IF NOT EXISTS initial_issuance (
    project TEXT PRIMARY KEY REFERENCES events(project),
    batch TEXT NOT NULL,
    proposal_json TEXT NOT NULL,
    FOREIGN KEY (project, batch) REFERENCES verified_batches(project, batch)
);
'''


def submit_installation(peer, operation, proposal):
    return request_json(peer, operation, proposal)


def lookup_installation(peer, project, installation):
    try:
        return request_json(peer, 'installation', {'project': project, 'installation': installation})
    except Problem as error:
        if error.status == 404 and error.code == 'unknown_installation':
            return None
        raise


def obtain_installation(peer, operation, proposal):
    # An ambiguous delivery is safe to resume by installation identity.
    try:
        outcome = lookup_installation(peer, proposal['project'], proposal['installation'])
        if outcome is None:
            outcome = submit_installation(peer, operation, proposal)
        return outcome
    except Problem as error:
        if error.status == 503 and error.code == 'peer_unavailable':
            return None
        raise


def published_payload(db, project, batch, confirmation):
    return {'project': project, 'batch': batch, 'state': 'confirmed',
            'official': read_official_ranking(db, project, 1), 'installation': confirmation}


def publish_initial(database, peer, project, batch):
    batch = identifier(batch, 'batch')
    with store(database, write=True) as db:
        event = get_event(db, project)
        original = db.execute('SELECT batch, proposal_json FROM initial_issuance WHERE project = ?',
                              (project,)).fetchone()
        if original is not None:
            if original['batch'] != batch:
                raise Problem(409, 'initial_batch_conflict', original['batch'])
            confirmation = read_install_confirmation(db, project, 1)
            if confirmation is not None:
                return published_payload(db, project, batch, confirmation)
            proposal = json.loads(original['proposal_json'])
        else:
            verified = verify_prelim_batch(db, project, batch)
            ranking = rank_prelim(verified.ranking_input())
            proposal = {'project': project, 'installation': 'initial', 'revision': 1,
                        'capacity': event.rules.capacity, 'groups': seed_initial_cards(event.rules, ranking)}
            db.execute('INSERT INTO initial_issuance VALUES (?, ?, ?)', (project, batch, dump(proposal)))
    outcome = obtain_installation(peer, 'install_initial', proposal)
    with store(database, write=True) as db:
        confirmation = read_install_confirmation(db, project, 1)
        if outcome is not None:
            if confirmation is None:
                ranking = rank_prelim(get_verified_batch(db, project, batch).ranking_input())
                save_ranking_version(db, project, 1, batch, ranking)
            confirmation = record_install_confirmation(db, proposal, outcome)
        if confirmation is not None:
            return published_payload(db, project, batch, confirmation)
    return {'project': project, 'batch': batch, 'state': 'pending'}
