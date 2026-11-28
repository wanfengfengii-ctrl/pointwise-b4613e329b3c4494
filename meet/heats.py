from meet.entries import Entry
from swimcore import Problem


SCHEMA = '''
CREATE TABLE IF NOT EXISTS prelim_assignments (
    project TEXT NOT NULL REFERENCES events(project),
    attempt INTEGER NOT NULL,
    competitor TEXT NOT NULL,
    PRIMARY KEY (project, attempt),
    UNIQUE (project, competitor)
);
'''


def lock_prelim_assignments(db, project, entries):
    db.executemany(
        'INSERT INTO prelim_assignments(project, attempt, competitor) VALUES (?, ?, ?)',
        ((project, entry.attempt, entry.competitor) for entry in entries),
    )


def list_prelim_assignments(db, project):
    rows = db.execute(
        'SELECT competitor, attempt FROM prelim_assignments WHERE project = ? ORDER BY attempt',
        (project,),
    )
    return tuple(Entry(**dict(row)) for row in rows)


def get_prelim_assignment(db, project, attempt):
    row = db.execute(
        'SELECT competitor, attempt FROM prelim_assignments WHERE project = ? AND attempt = ?',
        (project, attempt),
    ).fetchone()
    if row is None:
        raise Problem(404, 'unknown_attempt', attempt)
    return Entry(**dict(row))
