from start.cards import require_current_card
from start.evidence import find_launch_receipt, list_runs_in_start_order, record_run
from start.watches import normalize_lane_watches, plan_lane_watches
from swimcore import Problem, identifier, positive_int, text


def _frozen_pairs(run):
    return [(item['lane'], item['watch']) for item in run.lane_watches]


def launch_heat(db, project, group, card, request, lane_watches=None):
    group = positive_int(group, 'group')
    card = text(card, 'card')
    request = identifier(request, 'request')
    prior = find_launch_receipt(db, project, request)
    if prior is not None:
        if (prior.group, prior.card) != (group, card):
            raise Problem(409, 'launch_request_conflict', request)
        if lane_watches is not None and normalize_lane_watches(lane_watches) != _frozen_pairs(prior):
            raise Problem(409, 'launch_request_conflict', request)
        return prior
    if any(run.group == group for run in list_runs_in_start_order(db, project)):
        raise Problem(409, 'heat_already_started', group)
    current = require_current_card(db, project, group, card)
    plan = plan_lane_watches(current.lanes, lane_watches)
    return record_run(db, current, request, plan)
