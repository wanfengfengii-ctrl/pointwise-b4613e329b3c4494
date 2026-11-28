import json
from dataclasses import dataclass

from swimcore import Problem, dump


SCHEMA = '''
CREATE TABLE IF NOT EXISTS start_projects (
    project TEXT PRIMARY KEY,
    capacity INTEGER NOT NULL CHECK (capacity > 0)
);
CREATE TABLE IF NOT EXISTS start_cards (
    project TEXT NOT NULL REFERENCES start_projects(project),
    card TEXT NOT NULL,
    group_no INTEGER NOT NULL CHECK (group_no IN (1, 2)),
    lanes_json TEXT NOT NULL,
    PRIMARY KEY (project, card)
);
CREATE TABLE IF NOT EXISTS current_cards (
    project TEXT NOT NULL,
    group_no INTEGER NOT NULL CHECK (group_no IN (1, 2)),
    card TEXT NOT NULL,
    PRIMARY KEY (project, group_no),
    FOREIGN KEY (project, card) REFERENCES start_cards(project, card)
);
'''


@dataclass(frozen=True)
class StartCard:
    project: str
    group: int
    card: str
    lanes: list[dict]


def get_current_card(db, project, group):
    row = db.execute(
        '''SELECT c.card, c.lanes_json FROM current_cards AS current
           JOIN start_cards AS c ON c.project = current.project AND c.card = current.card
           WHERE current.project = ? AND current.group_no = ?''', (project, group),
    ).fetchone()
    if row is None:
        raise Problem(404, 'unknown_start_group', group)
    return StartCard(project, group, row['card'], json.loads(row['lanes_json']))


def install_card_set(db, project, installation, groups):
    for item in groups:
        group = item['group']
        lanes = item['lanes']
        try:
            previous = get_current_card(db, project, group)
        except Problem as error:
            if error.status != 404:
                raise
        else:
            if previous.lanes == lanes:
                continue
        card = f'{project}:{installation}:{group}'
        db.execute('INSERT INTO start_cards VALUES (?, ?, ?, ?)', (project, card, group, dump(lanes)))
        db.execute(
            '''INSERT INTO current_cards VALUES (?, ?, ?)
               ON CONFLICT(project, group_no) DO UPDATE SET card = excluded.card''',
            (project, group, card),
        )


def require_current_card(db, project, group, card):
    current = get_current_card(db, project, group)
    if current.card != card:
        raise Problem(409, 'card_not_current', group)
    return current
