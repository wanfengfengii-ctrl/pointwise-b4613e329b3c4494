from dataclasses import dataclass

from close.coverage import fetch_run_evidence
from meet.events import get_event
from swimcore import Problem, positive_int, store, text


SCHEMA = '''
CREATE TABLE IF NOT EXISTS final_finishes (
    project TEXT NOT NULL REFERENCES events(project),
    run_id TEXT NOT NULL,
    lane INTEGER NOT NULL,
    competitor TEXT NOT NULL,
    state TEXT NOT NULL,
    ms INTEGER,
    finish_id TEXT NOT NULL UNIQUE,
    PRIMARY KEY (run_id, lane)
);
'''


@dataclass(frozen=True)
class FinishRecord:
    project: str
    run_id: str
    lane: int
    competitor: str
    state: str
    ms: int | None
    finish_id: str


def read_finish_records(db, run_id):
    rows = db.execute('SELECT * FROM final_finishes WHERE run_id = ? ORDER BY lane', (run_id,))
    return [FinishRecord(**dict(row)) for row in rows]


def record_finish(database, peer, run_id, lane, state, ms=None):
    run_id = text(run_id, 'run_id')
    lane = positive_int(lane, 'lane')
    if state == 'finished':
        ms = positive_int(ms, 'ms')
    elif state != 'dnf' or ms is not None:
        raise Problem(400, 'invalid_finish_mark')
    with store(database) as db:
        original = lookup_finish(db, run_id, lane)
        if original is not None:
            return replay_finish(original, state, ms)
    run = fetch_run_evidence(peer, run_id)
    swimmer = next((entry['competitor'] for entry in run['lanes'] if entry['lane'] == lane), None)
    if swimmer is None:
        raise Problem(409, 'lane_not_in_run', lane)
    finish_id = f'{run_id}:finish:{lane}'
    project = run['project']
    with store(database, write=True) as db:
        original = lookup_finish(db, run_id, lane)
        if original is not None:
            return replay_finish(original, state, ms)
        get_event(db, project)
        db.execute('INSERT INTO final_finishes VALUES (?, ?, ?, ?, ?, ?, ?)',
                   (project, run_id, lane, swimmer, state, ms, finish_id))
    return FinishRecord(project, run_id, lane, swimmer, state, ms, finish_id)


def lookup_finish(db, run_id, lane):
    row = db.execute('SELECT * FROM final_finishes WHERE run_id = ? AND lane = ?',
                     (run_id, lane)).fetchone()
    return FinishRecord(**dict(row)) if row else None


def replay_finish(original, state, ms):
    if (original.state, original.ms) != (state, ms):
        raise Problem(409, 'finish_mark_conflict', original.finish_id)
    return original
