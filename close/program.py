from dataclasses import asdict

from close.coverage import check_finish_coverage, fetch_project_runs, fetch_run_offsets
from close.finishes import read_finish_records
from close.receipts import get_frozen_book, save_frozen_book
from close.standings import rank_final_heat
from close.watch_rank import rank_watch_heat
from meet.events import get_event
from swimcore import Problem, identifier, store


def lane_watch_plan(run):
    return run.get('lane_watches') or []


def missing_watch_signatures(runs, finishes, run_offsets):
    """Finished lanes whose watch has no signed offset interval block the sealing."""
    missing = []
    for run in runs:
        plan = lane_watch_plan(run)
        if not plan:
            continue
        watch_of = {entry['lane']: entry['watch'] for entry in plan}
        signed = {item['watch'] for item in run_offsets.get(run['run_id'], [])}
        for record in finishes[run['run_id']]:
            if record.state != 'finished':
                continue
            watch = watch_of.get(record.lane)
            if watch is None or watch not in signed:
                missing.append({'run_id': run['run_id'], 'lane': record.lane, 'watch': watch})
    return missing


def build_meet_book(db, event, book, runs, run_offsets):
    finishes = {run['run_id']: read_finish_records(db, run['run_id']) for run in runs}
    check_finish_coverage(event.rules, runs, finishes)
    missing = missing_watch_signatures(runs, finishes, run_offsets)
    if missing:
        raise Problem(409, 'incomplete_final_results',
                      {'missing_groups': [], 'missing_finishes': [], 'missing_signatures': missing})
    heats = []
    for run in sorted(runs, key=lambda item: item['start_order']):
        if lane_watch_plan(run):
            heats.append(rank_watch_heat(run, finishes[run['run_id']],
                                         run_offsets.get(run['run_id'], [])))
            continue
        standings = rank_final_heat(finishes[run['run_id']])
        heats.append({'group': run['group'], 'start_order': run['start_order'], 'run_id': run['run_id'],
                      'card': run['card'], 'request': run['request'],
                      'lanes': [asdict(standing) for standing in standings]})
    return {'project': event.project, 'book': book, 'heats': heats}


def close_event(database, peer, project, book):
    book = identifier(book, 'book')
    with store(database) as db:
        original = get_frozen_book(db, project, book)
        if original is not None:
            return original
        event = get_event(db, project)
    runs = fetch_project_runs(peer, project)
    run_offsets = {run['run_id']: (fetch_run_offsets(peer, project, run['run_id'])
                                   if lane_watch_plan(run) else []) for run in runs}
    with store(database, write=True) as db:
        original = get_frozen_book(db, project, book)
        if original is not None:
            return original
        snapshot = build_meet_book(db, event, book, runs, run_offsets)
        return save_frozen_book(db, project, book, snapshot)
