import json
from dataclasses import asdict, dataclass

from swimcore import Problem, dump


SCHEMA = '''
CREATE TABLE IF NOT EXISTS rankings (
    project TEXT NOT NULL REFERENCES events(project),
    revision INTEGER NOT NULL,
    origin TEXT NOT NULL,
    ranking_json TEXT NOT NULL,
    PRIMARY KEY (project, revision)
);
'''


@dataclass(frozen=True)
class RankingRow:
    place: int
    competitor: str
    attempt: int
    ms: int
    evidence: dict


def rank_prelim(entries):
    eligible = (entry for entry in entries if entry['ms'] is not None)
    ordered = sorted(eligible, key=lambda item: (item['ms'], item['attempt']))
    return [RankingRow(place, row['competitor'], row['attempt'], row['ms'], row['evidence'])
            for place, row in enumerate(ordered, 1)]


def save_ranking_version(db, project, revision, origin, rows):
    payload = [asdict(row) for row in rows]
    db.execute('INSERT INTO rankings VALUES (?, ?, ?, ?)', (project, revision, origin, dump(payload)))
    return {'project': project, 'revision': revision, 'origin': origin, 'rows': payload}


def read_official_ranking(db, project, revision=None):
    if revision is None:
        row = db.execute(
            '''SELECT revision, origin, ranking_json FROM rankings WHERE project = ?
               ORDER BY revision DESC LIMIT 1''', (project,),
        ).fetchone()
    else:
        row = db.execute(
            'SELECT revision, origin, ranking_json FROM rankings WHERE project = ? AND revision = ?',
            (project, revision),
        ).fetchone()
        if row is None:
            raise Problem(404, 'unknown_ranking_revision', revision)
    if row is None:
        return None
    return {'project': project, 'revision': row['revision'], 'origin': row['origin'],
            'rows': json.loads(row['ranking_json'])}
