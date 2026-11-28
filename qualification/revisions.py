import json

from meet.events import get_event
from qualification.dispatch import obtain_installation
from qualification.install_receipts import (
    read_install_confirmation, read_latest_confirmed_installation, record_install_confirmation,
)
from qualification.ranking import rank_prelim, read_official_ranking, save_ranking_version
from swimcore import Problem, dump, identifier, positive_int, store


SCHEMA = '''
CREATE TABLE IF NOT EXISTS corrections (
    project TEXT NOT NULL REFERENCES events(project),
    correction TEXT NOT NULL,
    competitor TEXT NOT NULL,
    ms INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    proposal_json TEXT NOT NULL,
    PRIMARY KEY (project, correction),
    UNIQUE (project, revision),
    FOREIGN KEY (project, revision) REFERENCES rankings(project, revision)
);
'''


def correction_row(db, project, correction):
    row = db.execute('SELECT * FROM corrections WHERE project = ? AND correction = ?',
                     (project, correction)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_correction', correction)
    return row


def correction_result(db, row):
    project, revision = row['project'], row['revision']
    confirmation = read_install_confirmation(db, project, revision)
    result = {'project': project, 'correction': row['correction'], 'revision': revision,
              'state': 'confirmed' if confirmation is not None else 'pending',
              'official': read_official_ranking(db, project, revision)}
    if confirmation is not None:
        result['installation'] = confirmation
    return result


def request_correction(database, peer, project, correction, competitor, ms):
    correction = identifier(correction, 'correction')
    competitor = identifier(competitor, 'competitor')
    ms = positive_int(ms, 'ms')
    with store(database, write=True) as db:
        try:
            prior = correction_row(db, project, correction)
        except Problem as error:
            if error.status != 404:
                raise
            prior = None
        if prior is not None:
            if (prior['competitor'], prior['ms']) != (competitor, ms):
                raise Problem(409, 'correction_conflict', correction)
        else:
            create_correction(db, project, correction, competitor, ms)
    return resume_correction(database, peer, project, correction)


def create_correction(db, project, correction, competitor, ms):
    get_event(db, project)
    official = read_official_ranking(db, project)
    if official is None:
        raise Problem(409, 'initial_publication_required')
    if db.execute('SELECT 1 FROM meet_books WHERE project = ? LIMIT 1', (project,)).fetchone():
        raise Problem(409, 'event_already_closed')
    if read_install_confirmation(db, project, official['revision']) is None:
        raise Problem(409, 'previous_correction_pending')
    row = next((item for item in official['rows'] if item['competitor'] == competitor), None)
    if row is None:
        raise Problem(404, 'unknown_eligible_competitor', competitor)
    row['ms'] = ms
    row['evidence'] = {**row['evidence'], 'correction': correction}
    ranked = rank_prelim(official['rows'])
    revision = official['revision'] + 1
    proposal = {'project': project, 'installation': 'correction:' + correction, 'revision': revision,
                'ranked': [item.competitor for item in ranked]}
    save_ranking_version(db, project, revision, correction, ranked)
    db.execute('INSERT INTO corrections VALUES (?, ?, ?, ?, ?, ?)',
               (project, correction, competitor, ms, revision, dump(proposal)))


def resume_correction(database, peer, project, correction):
    with store(database) as db:
        row = correction_row(db, project, correction)
        result = correction_result(db, row)
        if result['state'] == 'confirmed':
            return result
        proposal = json.loads(row['proposal_json'])
    outcome = obtain_installation(peer, 'install_correction', proposal)
    with store(database, write=True) as db:
        if outcome is not None:
            record_install_confirmation(db, proposal, outcome)
        return correction_result(db, correction_row(db, project, correction))


def get_qualification_status(db, project, correction=None):
    get_event(db, project)
    result = {'project': project, 'official': read_official_ranking(db, project),
              'confirmed_installation': read_latest_confirmed_installation(db, project)}
    if correction is not None:
        result['correction'] = correction_result(db, correction_row(db, project, correction))
    return result
