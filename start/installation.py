import json
from dataclasses import asdict

from meet.rules import FinalRules, normalize_final_rules, ordered_final_slots
from qualification.seeding import fill_lanes
from start.cards import get_current_card, install_card_set
from start.evidence import list_runs_in_start_order
from swimcore import Problem, dump, fields, identifier, positive_int


SCHEMA = '''
CREATE TABLE IF NOT EXISTS installations (
    project TEXT NOT NULL REFERENCES start_projects(project),
    installation TEXT NOT NULL,
    revision INTEGER NOT NULL,
    proposal_json TEXT NOT NULL,
    outcome_json TEXT NOT NULL,
    PRIMARY KEY (project, installation),
    UNIQUE (project, revision)
);
'''


def get_installation_outcome(db, project, installation):
    row = db.execute('SELECT outcome_json FROM installations WHERE project = ? AND installation = ?',
                     (project, installation)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_installation', installation)
    return json.loads(row[0])


def replay_installation(db, proposal):
    row = db.execute(
        'SELECT proposal_json, outcome_json FROM installations WHERE project = ? AND installation = ?',
        (proposal['project'], proposal['installation']),
    ).fetchone()
    if row is None:
        return None
    if dump(proposal) != row['proposal_json']:
        raise Problem(409, 'installation_conflict', proposal['installation'])
    return json.loads(row['outcome_json'])


def register_installation(db, proposal, groups, runs):
    project = proposal['project']
    installation = proposal['installation']
    revision = proposal['revision']
    install_card_set(db, project, installation, groups)
    outcome = {'project': project, 'installation': installation, 'revision': revision,
               'cards': [asdict(get_current_card(db, project, group)) for group in (1, 2)],
               'retained_runs': [{'group': run.group, 'run_id': run.run_id} for run in runs]}
    db.execute('INSERT INTO installations VALUES (?, ?, ?, ?, ?)',
               (project, installation, revision, dump(proposal), dump(outcome)))
    return outcome


def install_initial_cards(db, proposal):
    fields(proposal, ('project', 'installation', 'revision', 'capacity', 'groups'))
    project = identifier(proposal['project'], 'project')
    if proposal['installation'] != 'initial' or positive_int(proposal['revision'], 'revision') != 1:
        raise Problem(400, 'invalid_initial_identity')
    rules = normalize_final_rules(proposal['capacity'])
    groups = proposal['groups']
    if not isinstance(groups, list) or len(groups) != 2:
        raise Problem(400, 'invalid_initial_groups')
    seen = set()
    for group, item in enumerate(groups, 1):
        fields(item, ('group', 'lanes'))
        if positive_int(item['group'], 'group') != group:
            raise Problem(400, 'invalid_initial_group', group)
        lanes = item['lanes']
        if not isinstance(lanes, list) or len(lanes) != rules.capacity:
            raise Problem(400, 'invalid_initial_lanes', group)
        for lane, entry in enumerate(lanes, 1):
            fields(entry, ('lane', 'competitor'))
            competitor = identifier(entry['competitor'], 'competitor')
            if positive_int(entry['lane'], 'lane') != lane or competitor in seen:
                raise Problem(400, 'invalid_initial_assignment', entry)
            seen.add(competitor)
    prior = replay_installation(db, proposal)
    if prior is not None:
        return prior
    db.execute('INSERT INTO start_projects VALUES (?, ?)', (project, rules.capacity))
    return register_installation(db, proposal, groups, [])


def install_correction(db, proposal):
    fields(proposal, ('project', 'installation', 'revision', 'ranked'))
    project = identifier(proposal['project'], 'project')
    revision = positive_int(proposal['revision'], 'revision')
    installation = proposal['installation']
    if not isinstance(installation, str) or not installation.startswith('correction:'):
        raise Problem(400, 'invalid_correction_identity')
    identifier(installation.removeprefix('correction:'), 'correction')
    ranked = proposal['ranked']
    if not isinstance(ranked, list):
        raise Problem(400, 'ranked_candidates_required')
    members = {identifier(name, 'competitor') for name in ranked}
    if len(members) != len(ranked):
        raise Problem(400, 'duplicate_ranked_candidate')
    prior = replay_installation(db, proposal)
    if prior is not None:
        return prior
    row = db.execute('SELECT capacity FROM start_projects WHERE project = ?', (project,)).fetchone()
    if row is None:
        raise Problem(409, 'initial_installation_required')
    rules = FinalRules(row['capacity'])
    current_revision = db.execute('SELECT MAX(revision) FROM installations WHERE project = ?',
                                  (project,)).fetchone()[0]
    if revision != current_revision + 1:
        raise Problem(409, 'installation_revision_conflict', current_revision)
    current_members = {entry['competitor'] for group in (1, 2)
                       for entry in get_current_card(db, project, group).lanes}
    if not current_members <= members:
        raise Problem(400, 'ranking_omits_current_swimmer', sorted(current_members - members))

    # The handler holds the same SQLite write boundary used for first launches.
    runs = list_runs_in_start_order(db, project)
    occupied = {entry['competitor'] for run in runs for entry in run.lanes}
    started_groups = {run.group for run in runs}
    remaining = (name for name in ranked if name not in occupied)
    slots = (slot for slot in ordered_final_slots(rules) if slot[0] not in started_groups)
    groups = fill_lanes(remaining, slots)
    return register_installation(db, proposal, groups, runs)
