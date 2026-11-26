from relay_core import ApiError
from stations.receipt_proofs import decode_receipt, verify_receipt


def split_of(envelope):
    return getattr(envelope, 'split', None)


def position_of(envelope, station):
    try:
        return envelope.stations.index(station) + 1
    except ValueError as exc:
        raise ApiError(409, 'wrong_station', station=station) from exc


def predecessor_station(envelope, station):
    split = split_of(envelope)
    if split is None:
        position = position_of(envelope, station)
        if position == 1:
            return None
        return envelope.stations[position - 2]

    if station == split['start']:
        return None
    for branch in ('left', 'right'):
        stations = split[branch]
        if station in stations:
            index = stations.index(station)
            return split['start'] if index == 0 else stations[index - 1]
    if station == split['join']:
        return None
    if station == envelope.stations[-1]:
        return split['join']
    raise ApiError(409, 'wrong_station', station=station)


def onward_station(envelope, station):
    split = split_of(envelope)
    if split is None:
        position = position_of(envelope, station)
        return None if position == len(envelope.stations) else envelope.stations[position]

    if station == split['start']:
        raise ApiError(500, 'split_start_has_two_destinations')
    for branch in ('left', 'right'):
        stations = split[branch]
        if station in stations:
            index = stations.index(station)
            return split['join'] if index == len(stations) - 1 else stations[index + 1]
    if station == split['join']:
        return envelope.stations[-1]
    return None


def start_destinations(envelope):
    split = split_of(envelope)
    if split is None:
        return None
    return [split['left'][0], split['right'][0]]


def branch_tail(envelope, branch):
    return split_of(envelope)[branch][-1]


def branch_for_tail(envelope, station):
    split = split_of(envelope)
    for branch in ('left', 'right'):
        if station == branch_tail(envelope, branch):
            return branch
    return None


def valid_branch_tail(key, envelope, supplied):
    receipt = decode_receipt(supplied)
    branch = branch_for_tail(envelope, receipt.station) if split_of(envelope) else None
    if branch is None:
        raise ApiError(409, 'wrong_branch_tail', station=receipt.station)
    expected_position = position_of(envelope, receipt.station)
    if (not verify_receipt(key, receipt)
            or receipt.issue_id != envelope.issue_id
            or receipt.round_id != envelope.round_id
            or receipt.route != envelope.route
            or receipt.version != envelope.version
            or receipt.position != expected_position
            or not receipt.previous_id):
        raise ApiError(409, 'wrong_branch_tail', station=receipt.station)
    return branch, receipt
