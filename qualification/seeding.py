from meet.rules import ordered_final_slots
from swimcore import Problem


def fill_lanes(candidates, slots):
    pool = iter(candidates)
    groups = {}
    for group, lane in slots:
        try:
            competitor = next(pool)
        except StopIteration:
            raise Problem(409, 'insufficient_eligible_swimmers') from None
        groups.setdefault(group, []).append({'lane': lane, 'competitor': competitor})
    return [{'group': group, 'lanes': lanes} for group, lanes in groups.items()]


def seed_initial_cards(rules, ranking):
    if len(ranking) < 2 * rules.capacity:
        raise Problem(409, 'insufficient_eligible_swimmers',
                      {'qualified': len(ranking), 'required': 2 * rules.capacity})
    return fill_lanes((row.competitor for row in ranking), ordered_final_slots(rules))
