from dataclasses import dataclass

from close.finishes import FinishRecord


@dataclass(frozen=True)
class FinalStanding:
    run_id: str
    lane: int
    competitor: str
    state: str
    ms: int | None
    place: int | None
    finish_id: str


def rank_final_heat(records: list[FinishRecord]):
    completed = sorted((record for record in records if record.state == 'finished'),
                       key=lambda record: (record.ms, record.lane))
    first_place_at_time = {}
    for place, record in enumerate(completed, 1):
        first_place_at_time.setdefault(record.ms, place)
    return [FinalStanding(record.run_id, record.lane, record.competitor, record.state,
                          record.ms, first_place_at_time.get(record.ms), record.finish_id)
            for record in sorted(records, key=lambda record: record.lane)]
