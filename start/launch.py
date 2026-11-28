from start.cards import require_current_card
from start.evidence import find_launch_receipt, list_runs_in_start_order, record_run
from swimcore import Problem, identifier, positive_int, text


def launch_heat(db, project, group, card, request):
    group = positive_int(group, 'group')
    card = text(card, 'card')
    request = identifier(request, 'request')
    prior = find_launch_receipt(db, project, request)
    if prior is not None:
        if (prior.group, prior.card) != (group, card):
            raise Problem(409, 'launch_request_conflict', request)
        return prior
    if any(run.group == group for run in list_runs_in_start_order(db, project)):
        raise Problem(409, 'heat_already_started', group)
    current = require_current_card(db, project, group, card)
    return record_run(db, current, request)
