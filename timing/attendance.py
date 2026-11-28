from dataclasses import dataclass

from swimcore import Problem, positive_int


@dataclass(frozen=True)
class PrelimMark:
    state: str
    ms: int | None


def parse_prelim_mark(state, ms):
    if state == 'timed':
        return PrelimMark(state, positive_int(ms, 'ms'))
    if state == 'absent' and ms is None:
        return PrelimMark(state, None)
    raise Problem(400, 'invalid_prelim_mark')


def eligible_time(mark):
    return mark.ms if mark.state == 'timed' else None
