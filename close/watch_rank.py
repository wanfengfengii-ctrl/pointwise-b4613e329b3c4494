from swimcore import Problem


def _feasible(nodes, edges):
    """Difference-constraint feasibility: edges (u, v, c) encode value[v] <= value[u] + c.

    All constants are integers and the constraint matrix is totally unimodular, so
    real feasibility coincides with integer feasibility.  A start distance of zero is
    equivalent to a virtual source joined to every node with weight zero; a negative
    cycle after |nodes| passes means the system is infeasible.
    """
    distance = {node: 0 for node in nodes}
    for _ in range(len(nodes)):
        changed = False
        for source, target, weight in edges:
            candidate = distance[source] + weight
            if candidate < distance[target]:
                distance[target] = candidate
                changed = True
        if not changed:
            return True
    return False


def effective_bounds(intervals, finished):
    """Tighten each signed interval by the positivity requirement on finished times.

    ``intervals`` maps watch -> (low, high) signed by the finish verifier.  Every
    finished lane must end up with a strictly positive corrected time, and lanes on
    one watch share the same offset, so the bound is ``offset > -min(raw)``.
    """
    bounds = {}
    minima = {}
    for lane, raw, watch in finished:
        minima[watch] = min(minima.get(watch, raw), raw)
    for watch, (low, high) in intervals.items():
        if watch in minima:
            low = max(low, 1 - minima[watch])
        bounds[watch] = (low, high)
    return bounds


def reachable_places(finished, watch_of, bounds):
    """Return {lane: sorted list of achievable competition places}.

    ``finished`` is a list of (lane, raw) pairs, ``watch_of`` maps lane -> watch and
    ``bounds`` maps watch -> (low, high) inclusive integer offset interval already
    tightened for positivity.  Times are raw + offset(watch).  A place equals one
    plus the number of lanes with a strictly smaller time, so we enumerate which
    subset of rivals is strictly faster and test the resulting integer difference
    system; equal corrected times can never be split, which yields the gaps a plain
    interval of ranks would miss.  Intervals are never walked millisecond by
    millisecond.
    """
    watch_nodes = {watch: index + 1 for index, watch in enumerate(sorted(bounds))}
    zero = 0
    node_count = len(watch_nodes) + 1
    base = []
    for watch, (low, high) in bounds.items():
        node = watch_nodes[watch]
        base.append((zero, node, high))
        base.append((node, zero, -low))

    places = {}
    for lane, raw in finished:
        if watch_of[lane] not in watch_nodes:
            raise Problem(409, 'unscheduled_watch', watch_of[lane])
        others = [(other_lane, other_raw) for other_lane, other_raw in finished if other_lane != lane]
        here = watch_nodes[watch_of[lane]]
        reachable = set()
        for mask in range(1 << len(others)):
            edges = list(base)
            for index, (other_lane, other_raw) in enumerate(others):
                there = watch_nodes[watch_of[other_lane]]
                if mask >> index & 1:
                    # strictly faster: raw_other + offset_there < raw + offset_here
                    edges.append((here, there, raw - other_raw - 1))
                else:
                    # not strictly faster: corrected time is greater than or equal
                    edges.append((there, here, other_raw - raw))
            if _feasible(range(node_count), edges):
                reachable.add(1 + bin(mask).count('1'))
        places[lane] = sorted(reachable)
    return places


def rank_watch_heat(run, records, offsets):
    """Build a standings heat whose basis is per-watch raw readings plus signed offsets."""
    lane_watches = run['lane_watches']
    watch_of = {item['lane']: item['watch'] for item in lane_watches}
    signed = {}
    for item in offsets:
        signed[item['watch']] = (item['low'], item['high'])

    finished = [(record.lane, record.ms) for record in records if record.state == 'finished']
    for lane, _ in finished:
        watch = watch_of.get(lane)
        if watch is None:
            raise Problem(409, 'missing_lane_watch', {'run_id': run['run_id'], 'lane': lane})
        if watch not in signed:
            raise Problem(409, 'missing_watch_signature',
                          {'run_id': run['run_id'], 'watches': [watch]})

    intervals = {watch: signed[watch] for watch in {watch_of[lane] for lane, _ in finished}}
    bounds = effective_bounds(intervals, [(lane, raw, watch_of[lane]) for lane, raw in finished])
    for watch, (low, high) in bounds.items():
        if low > high:
            raise Problem(409, 'infeasible_finish_times',
                          {'run_id': run['run_id'], 'watch': watch})
    places = reachable_places(finished, watch_of, bounds)

    lanes = []
    for record in sorted(records, key=lambda item: item.lane):
        watch = watch_of.get(record.lane)
        if record.state == 'finished':
            reachable = places[record.lane]
            place = reachable[0] if len(reachable) == 1 else None
            raw_ms = record.ms
        else:
            reachable = []
            place = None
            raw_ms = None
        lanes.append({'run_id': record.run_id, 'lane': record.lane, 'competitor': record.competitor,
                      'state': record.state, 'ms': raw_ms, 'watch': watch,
                      'place': place, 'places': reachable, 'finish_id': record.finish_id})

    return {'group': run['group'], 'start_order': run['start_order'], 'run_id': run['run_id'],
            'card': run['card'], 'request': run['request'], 'timing': 'watch_offsets',
            'lane_watches': [dict(item) for item in lane_watches],
            'offsets': [dict(item) for item in offsets], 'lanes': lanes}
