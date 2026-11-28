from meet.heats import get_prelim_assignment
from swimcore import Problem, identifier, positive_int
from timing.attendance import parse_prelim_mark


SCHEMA = '''
CREATE TABLE IF NOT EXISTS prelim_readings (
    sequence INTEGER PRIMARY KEY,
    project TEXT NOT NULL,
    reading TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    state TEXT NOT NULL,
    ms INTEGER,
    UNIQUE (project, reading),
    FOREIGN KEY (project, attempt) REFERENCES prelim_assignments(project, attempt)
);
CREATE INDEX IF NOT EXISTS prelim_evidence_by_attempt ON prelim_readings(project, attempt, sequence);
'''


def get_prelim_reading(db, project, reading):
    row = db.execute(
        'SELECT project, reading, attempt, state, ms FROM prelim_readings WHERE project = ? AND reading = ?',
        (project, reading),
    ).fetchone()
    if row is None:
        raise Problem(404, 'unknown_reading', reading)
    return dict(row)


def list_attempt_readings(db, project, attempt):
    rows = db.execute(
        '''SELECT reading, state, ms FROM prelim_readings
           WHERE project = ? AND attempt = ? ORDER BY sequence''',
        (project, attempt),
    )
    return [dict(row) for row in rows]


def record_prelim_reading(db, project, reading, attempt, state, ms=None):
    reading = identifier(reading, 'reading')
    attempt = positive_int(attempt, 'attempt')
    mark = parse_prelim_mark(state, ms)
    payload = dict(project=project, reading=reading, attempt=attempt, state=mark.state, ms=mark.ms)
    try:
        original = get_prelim_reading(db, project, reading)
    except Problem as error:
        if error.status != 404:
            raise
    else:
        if payload != original:
            raise Problem(409, 'reading_conflict', reading)
        return original
    get_prelim_assignment(db, project, attempt)
    prior = list_attempt_readings(db, project, attempt)
    if prior and (prior[0]['state'], prior[0]['ms']) != (mark.state, mark.ms):
        raise Problem(409, 'attempt_mark_conflict', attempt)
    db.execute(
        '''INSERT INTO prelim_readings(project, reading, attempt, state, ms)
           VALUES (:project, :reading, :attempt, :state, :ms)''', payload,
    )
    return get_prelim_reading(db, project, reading)
