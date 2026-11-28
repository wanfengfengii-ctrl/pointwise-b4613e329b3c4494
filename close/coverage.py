from meet.rules import ordered_final_slots
from swimcore import Problem, request_json


def fetch_run_evidence(peer, run_id):
    return request_json(peer, 'run', {'run_id': run_id})


def fetch_project_runs(peer, project):
    return request_json(peer, 'runs', {'project': project})['runs']


def fetch_run_offsets(peer, project, run_id):
    return request_json(peer, 'run_offsets', {'project': project, 'run_id': run_id})['offsets']


def check_finish_coverage(rules, runs, finishes):
    by_group = {run['group']: run for run in runs}
    required = {}
    for group, lane in ordered_final_slots(rules):
        required.setdefault(group, set()).add(lane)
    missing_groups = sorted(required.keys() - by_group.keys())
    missing_finishes = []
    for run in runs:
        actual = {entry['lane']: entry['competitor'] for entry in run['lanes']}
        if actual.keys() != required.get(run['group'], set()):
            raise Problem(409, 'invalid_run_coverage', run['run_id'])
        recorded = finishes[run['run_id']]
        recorded_lanes = {record.lane: record.competitor for record in recorded}
        if any(actual.get(lane) != competitor for lane, competitor in recorded_lanes.items()):
            raise Problem(409, 'finish_identity_mismatch', run['run_id'])
        missing_finishes.extend({'run_id': run['run_id'], 'lane': lane}
                                for lane in sorted(actual.keys() - recorded_lanes.keys()))
    if missing_groups or missing_finishes:
        raise Problem(409, 'incomplete_final_results',
                      {'missing_groups': missing_groups, 'missing_finishes': missing_finishes})
