from dataclasses import asdict

from close.coverage import check_finish_coverage, fetch_project_runs
from close.finishes import read_finish_records
from close.receipts import get_frozen_book, save_frozen_book
from close.standings import rank_final_heat
from meet.events import get_event
from swimcore import identifier, store


def build_meet_book(db, event, book, runs):
    finishes = {run['run_id']: read_finish_records(db, run['run_id']) for run in runs}
    check_finish_coverage(event.rules, runs, finishes)
    heats = []
    for run in sorted(runs, key=lambda item: item['start_order']):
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
    with store(database, write=True) as db:
        original = get_frozen_book(db, project, book)
        if original is not None:
            return original
        snapshot = build_meet_book(db, event, book, runs)
        return save_frozen_book(db, project, book, snapshot)
