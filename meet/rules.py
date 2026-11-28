from dataclasses import dataclass

from swimcore import positive_int


@dataclass(frozen=True)
class FinalRules:
    capacity: int


def normalize_final_rules(capacity):
    return FinalRules(positive_int(capacity, 'capacity'))


def ordered_final_slots(rules):
    for group in (1, 2):
        for lane in range(1, rules.capacity + 1):
            yield group, lane
