import json
from dataclasses import asdict, dataclass

from swimcore import Problem, dump, identifier
from timing.verification import VerifiedAttempt, reconcile_prelim_attempts


SCHEMA = '''
CREATE TABLE IF NOT EXISTS verified_batches (
    project TEXT NOT NULL REFERENCES events(project),
    batch TEXT NOT NULL,
    attempts_json TEXT NOT NULL,
    PRIMARY KEY (project, batch)
);
'''


@dataclass(frozen=True)
class VerifiedBatch:
    project: str
    batch: str
    attempts: list[VerifiedAttempt]

    def ranking_input(self):
        return [dict(competitor=row.competitor, attempt=row.attempt, ms=row.ms,
                     evidence={'batch': self.batch, 'readings': row.readings}) for row in self.attempts]


def get_verified_batch(db, project, batch):
    row = db.execute(
        'SELECT attempts_json FROM verified_batches WHERE project = ? AND batch = ?', (project, batch),
    ).fetchone()
    if row is None:
        raise Problem(404, 'unknown_batch', batch)
    return VerifiedBatch(project, batch, [VerifiedAttempt(**item) for item in json.loads(row[0])])


def verify_prelim_batch(db, project, batch):
    batch = identifier(batch, 'batch')
    try:
        return get_verified_batch(db, project, batch)
    except Problem as error:
        if error.status != 404:
            raise
    attempts = reconcile_prelim_attempts(db, project)
    db.execute('INSERT INTO verified_batches VALUES (?, ?, ?)',
               (project, batch, dump([asdict(item) for item in attempts])))
    return VerifiedBatch(project, batch, attempts)
