import json
from dataclasses import dataclass

from swimcore import Problem, dump, fields, identifier, integer, positive_int, text


SCHEMA = '''
CREATE TABLE IF NOT EXISTS run_lane_watches (
    run_id TEXT NOT NULL,
    lane INTEGER NOT NULL,
    watch TEXT NOT NULL,
    PRIMARY KEY (run_id, lane)
);
CREATE TABLE IF NOT EXISTS watch_signatures (
    project TEXT NOT NULL,
    signature TEXT NOT NULL,
    run_id TEXT NOT NULL,
    offsets_json TEXT NOT NULL,
    PRIMARY KEY (project, signature)
);
CREATE TABLE IF NOT EXISTS watch_offsets (
    run_id TEXT NOT NULL,
    watch TEXT NOT NULL,
    low INTEGER NOT NULL,
    high INTEGER NOT NULL,
    signature TEXT NOT NULL,
    PRIMARY KEY (run_id, watch)
);
'''

MAX_WATCHES_PER_RUN = 4


@dataclass(frozen=True)
class SignedOffset:
    watch: str
    low: int
    high: int
    signature: str


def normalize_lane_watches(rows):
    """Freeze the per-lane watch usage declared at launch as sorted (lane, watch) pairs."""
    if not isinstance(rows, list) or not rows:
        raise Problem(400, 'lane_watches_required')
    pairs = []
    seen = set()
    for row in rows:
        fields(row, ('lane', 'watch'))
        lane = positive_int(row['lane'], 'lane')
        watch = identifier(row['watch'], 'watch')
        if lane in seen:
            raise Problem(400, 'duplicate_lane_watch', lane)
        seen.add(lane)
        pairs.append((lane, watch))
    pairs.sort()
    return pairs


def plan_lane_watches(card_lanes, rows):
    """Validate the launch-time watch plan against the lanes actually installed."""
    if rows is None:
        return None
    pairs = normalize_lane_watches(rows)
    installed = {entry['lane'] for entry in card_lanes}
    declared = {lane for lane, _ in pairs}
    if declared != installed:
        raise Problem(400, 'lane_watch_coverage',
                      {'lanes': sorted(installed), 'declared': sorted(declared)})
    watches = {watch for _, watch in pairs}
    if len(watches) > MAX_WATCHES_PER_RUN:
        raise Problem(400, 'too_many_run_watches',
                      {'declared': len(watches), 'allowed': MAX_WATCHES_PER_RUN})
    return pairs


def normalize_offset_rows(rows):
    if not isinstance(rows, list) or not rows:
        raise Problem(400, 'offsets_required')
    normalized = []
    seen = set()
    for row in rows:
        fields(row, ('watch', 'low', 'high'))
        watch = identifier(row['watch'], 'watch')
        low = integer(row['low'], 'low')
        high = integer(row['high'], 'high')
        if low > high:
            raise Problem(400, 'invalid_offset_interval', watch)
        if watch in seen:
            raise Problem(400, 'duplicate_watch_offset', watch)
        seen.add(watch)
        normalized.append({'watch': watch, 'low': low, 'high': high})
    normalized.sort(key=lambda item: item['watch'])
    return normalized


def record_lane_watches(db, run_id, lane_watches):
    db.executemany('INSERT INTO run_lane_watches(run_id, lane, watch) VALUES (?, ?, ?)',
                   ((run_id, lane, watch) for lane, watch in lane_watches))


def read_lane_watches(db, run_id):
    rows = db.execute('SELECT lane, watch FROM run_lane_watches WHERE run_id = ? ORDER BY lane',
                      (run_id,))
    return [{'lane': row['lane'], 'watch': row['watch']} for row in rows]


def run_watch_set(db, run_id):
    rows = db.execute('SELECT DISTINCT watch FROM run_lane_watches WHERE run_id = ?', (run_id,))
    return {row['watch'] for row in rows}


def signature_receipt(project, run_id, signature, offsets):
    return {'project': project, 'run_id': run_id, 'signature': signature,
            'offsets': [dict(item) for item in offsets]}


def sign_watch_offsets(db, project, run_id, signature, offsets):
    project = identifier(project, 'project')
    run_id = text(run_id, 'run_id')
    signature = identifier(signature, 'signature')
    rows = normalize_offset_rows(offsets)

    stored = db.execute(
        'SELECT run_id, offsets_json FROM watch_signatures WHERE project = ? AND signature = ?',
        (project, signature)).fetchone()
    if stored is not None:
        if stored['run_id'] != run_id:
            raise Problem(409, 'signature_cross_run', signature)
        if json.loads(stored['offsets_json']) != rows:
            raise Problem(409, 'signature_conflict', signature)
        return signature_receipt(project, run_id, signature, rows)

    run = db.execute('SELECT project FROM runs WHERE run_id = ?', (run_id,)).fetchone()
    if run is None:
        raise Problem(404, 'unknown_run', run_id)
    if run['project'] != project:
        raise Problem(409, 'run_project_mismatch', run_id)

    known_watches = run_watch_set(db, run_id)
    for item in rows:
        if item['watch'] not in known_watches:
            raise Problem(409, 'unknown_run_watch', {'run_id': run_id, 'watch': item['watch']})

    for item in rows:
        signed = db.execute('SELECT signature FROM watch_offsets WHERE run_id = ? AND watch = ?',
                            (run_id, item['watch'])).fetchone()
        if signed is not None:
            raise Problem(409, 'watch_already_signed',
                          {'run_id': run_id, 'watch': item['watch'], 'signature': signed['signature']})

    db.execute('INSERT INTO watch_signatures VALUES (?, ?, ?, ?)',
               (project, signature, run_id, dump(rows)))
    db.executemany(
        'INSERT INTO watch_offsets(run_id, watch, low, high, signature) VALUES (?, ?, ?, ?, ?)',
        ((run_id, item['watch'], item['low'], item['high'], signature) for item in rows))
    return signature_receipt(project, run_id, signature, rows)


def read_signature(db, project, signature):
    row = db.execute(
        'SELECT run_id, offsets_json FROM watch_signatures WHERE project = ? AND signature = ?',
        (project, signature)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_signature', signature)
    return signature_receipt(project, row['run_id'], signature, json.loads(row['offsets_json']))


def read_run_offsets(db, project, run_id):
    run = db.execute('SELECT project FROM runs WHERE run_id = ?', (run_id,)).fetchone()
    if run is None:
        raise Problem(404, 'unknown_run', run_id)
    if run['project'] != project:
        raise Problem(409, 'run_project_mismatch', run_id)
    rows = db.execute(
        'SELECT watch, low, high, signature FROM watch_offsets WHERE run_id = ? ORDER BY watch',
        (run_id,))
    return {'project': project, 'run_id': run_id, 'offsets': [dict(row) for row in rows]}
