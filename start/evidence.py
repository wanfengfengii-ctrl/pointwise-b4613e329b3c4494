import json
from dataclasses import dataclass

from start.watches import read_lane_watches, record_lane_watches
from swimcore import Problem, dump


SCHEMA = '''
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    project TEXT NOT NULL,
    group_no INTEGER NOT NULL,
    start_order INTEGER NOT NULL,
    request_id TEXT NOT NULL,
    card TEXT NOT NULL,
    lanes_json TEXT NOT NULL,
    UNIQUE (project, group_no),
    UNIQUE (project, request_id),
    UNIQUE (project, start_order),
    FOREIGN KEY (project, card) REFERENCES start_cards(project, card)
);
'''


@dataclass(frozen=True)
class RunEvidence:
    project: str
    group: int
    run_id: str
    request: str
    card: str
    start_order: int
    lanes: list[dict]
    lane_watches: list[dict]


def evidence(db, row):
    return RunEvidence(row['project'], row['group_no'], row['run_id'], row['request_id'],
                       row['card'], row['start_order'], json.loads(row['lanes_json']),
                       read_lane_watches(db, row['run_id']))


def record_run(db, card, request, lane_watches):
    project = card.project
    order = db.execute('SELECT COALESCE(MAX(start_order), 0) + 1 FROM runs WHERE project = ?',
                       (project,)).fetchone()[0]
    run_id = f'{project}:run:{card.group}'
    db.execute('INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?)',
               (run_id, project, card.group, order, request, card.card, dump(card.lanes)))
    if lane_watches is not None:
        record_lane_watches(db, run_id, lane_watches)
    return get_run(db, run_id)


def find_launch_receipt(db, project, request):
    row = db.execute('SELECT * FROM runs WHERE project = ? AND request_id = ?', (project, request)).fetchone()
    return evidence(db, row) if row else None


def get_run(db, run_id):
    row = db.execute('SELECT * FROM runs WHERE run_id = ?', (run_id,)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_run', run_id)
    return evidence(db, row)


def list_runs_in_start_order(db, project):
    return [evidence(db, row) for row in db.execute(
        'SELECT * FROM runs WHERE project = ? ORDER BY start_order', (project,))]
