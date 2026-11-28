import json

from swimcore import dump


SCHEMA = '''
CREATE TABLE IF NOT EXISTS meet_books (
    project TEXT NOT NULL REFERENCES events(project),
    book TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    PRIMARY KEY (project, book)
);
'''


def get_frozen_book(db, project, book):
    row = db.execute('SELECT snapshot_json FROM meet_books WHERE project = ? AND book = ?',
                     (project, book)).fetchone()
    return json.loads(row[0]) if row else None


def save_frozen_book(db, project, book, snapshot):
    db.execute('INSERT INTO meet_books VALUES (?, ?, ?)', (project, book, dump(snapshot)))
    return snapshot
