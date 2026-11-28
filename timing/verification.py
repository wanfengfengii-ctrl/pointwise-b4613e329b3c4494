from dataclasses import dataclass

from meet.heats import list_prelim_assignments
from swimcore import Problem
from timing.attendance import PrelimMark, eligible_time
from timing.readings import list_attempt_readings


@dataclass(frozen=True)
class VerifiedAttempt:
    attempt: int
    competitor: str
    state: str
    ms: int | None
    readings: list[str]


def reconcile_prelim_attempts(db, project):
    entries = list_prelim_assignments(db, project)
    if not entries:
        raise Problem(404, 'unknown_project', project)
    missing = []
    verified = []
    for entry in entries:
        readings = list_attempt_readings(db, project, entry.attempt)
        if not readings:
            missing.append(entry.attempt)
            continue
        first = readings[0]
        mark = PrelimMark(first['state'], first['ms'])
        verified.append(VerifiedAttempt(entry.attempt, entry.competitor, mark.state,
                                        eligible_time(mark), [row['reading'] for row in readings]))
    if missing:
        raise Problem(409, 'missing_prelim_evidence', missing)
    return verified
