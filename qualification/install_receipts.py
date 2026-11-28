import json

from swimcore import Problem, dump


SCHEMA = '''
CREATE TABLE IF NOT EXISTS install_confirmations (
    project TEXT NOT NULL REFERENCES events(project),
    revision INTEGER NOT NULL,
    installation TEXT NOT NULL,
    outcome_json TEXT NOT NULL,
    PRIMARY KEY (project, revision),
    UNIQUE (project, installation)
);
'''


def read_install_confirmation(db, project, revision):
    row = db.execute(
        'SELECT outcome_json FROM install_confirmations WHERE project = ? AND revision = ?',
        (project, revision),
    ).fetchone()
    return json.loads(row[0]) if row else None


def read_latest_confirmed_installation(db, project):
    row = db.execute(
        '''SELECT outcome_json FROM install_confirmations WHERE project = ?
           ORDER BY revision DESC LIMIT 1''', (project,),
    ).fetchone()
    return json.loads(row[0]) if row else None


def record_install_confirmation(db, proposal, outcome):
    identity = ('project', 'revision', 'installation')
    if any(outcome.get(key) != proposal[key] for key in identity):
        raise Problem(502, 'installation_identity_mismatch')
    cards = outcome.get('cards')
    if not isinstance(cards, list) or len(cards) != 2 or any(
        not isinstance(card, dict) or card.get('project') != proposal['project']
        or card.get('group') != group or not isinstance(card.get('lanes'), list)
        or not isinstance(card.get('card'), str)
        for group, card in enumerate(cards, 1)
    ):
        raise Problem(502, 'invalid_installation_outcome')
    project = proposal['project']
    revision = proposal['revision']
    original = read_install_confirmation(db, project, revision)
    if original is not None:
        if original != outcome:
            raise Problem(502, 'installation_outcome_changed')
        return original
    db.execute('INSERT INTO install_confirmations VALUES (?, ?, ?, ?)',
               (project, revision, proposal['installation'], dump(outcome)))
    return outcome
