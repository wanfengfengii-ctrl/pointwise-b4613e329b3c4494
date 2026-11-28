from dataclasses import asdict, dataclass

from meet.entries import Entry, normalize_entries
from meet.heats import list_prelim_assignments, lock_prelim_assignments
from meet.rules import FinalRules, normalize_final_rules
from swimcore import Problem, identifier


SCHEMA = '''
CREATE TABLE IF NOT EXISTS events (
    project TEXT PRIMARY KEY,
    capacity INTEGER NOT NULL CHECK (capacity > 0)
);
'''


@dataclass(frozen=True)
class Event:
    project: str
    rules: FinalRules
    entries: tuple[Entry, ...]

    def payload(self):
        return {'project': self.project, 'capacity': self.rules.capacity,
                'entries': [asdict(entry) for entry in self.entries]}


def get_event(db, project):
    row = db.execute('SELECT capacity FROM events WHERE project = ?', (project,)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_project', project)
    return Event(project, FinalRules(row['capacity']), list_prelim_assignments(db, project))


def setup_event(db, project, capacity, entries):
    project = identifier(project, 'project')
    proposal = Event(project, normalize_final_rules(capacity), normalize_entries(entries))
    row = db.execute('SELECT 1 FROM events WHERE project = ?', (project,)).fetchone()
    if row is not None:
        original = get_event(db, project)
        if original != proposal:
            raise Problem(409, 'configuration_conflict', project)
        return original
    db.execute('INSERT INTO events VALUES (?, ?)', (project, proposal.rules.capacity))
    lock_prelim_assignments(db, project, proposal.entries)
    return proposal
