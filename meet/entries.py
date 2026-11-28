from dataclasses import dataclass

from swimcore import Problem, fields, identifier, positive_int


@dataclass(frozen=True)
class Entry:
    competitor: str
    attempt: int


def normalize_entries(rows):
    if not isinstance(rows, list) or not rows:
        raise Problem(400, 'entries_required')
    entries = []
    competitors = set()
    attempts = set()
    for row in rows:
        fields(row, ('competitor', 'attempt'))
        competitor = identifier(row['competitor'], 'competitor')
        attempt = positive_int(row['attempt'], 'attempt')
        if competitor in competitors or attempt in attempts:
            raise Problem(400, 'duplicate_prelim_assignment', row)
        competitors.add(competitor)
        attempts.add(attempt)
        entries.append(Entry(competitor, attempt))
    return tuple(sorted(entries, key=lambda entry: entry.attempt))
