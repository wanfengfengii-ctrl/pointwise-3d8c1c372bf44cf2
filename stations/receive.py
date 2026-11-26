from dispatch.envelopes import decode_envelope, verify_envelope
from relay_core import ApiError, canonical, require_id
from stations.continuation import issue_continuation, read_continuation
from routes.topology import onward_station, valid_branch_tail
from stations.onward import build_receive_response, next_station
from stations.predecessors import check_predecessor
from stations.receipt_proofs import make_receipt
from stations.round_manifest import get_station_round, require_fixed_stop


def _fingerprint(data, supplied, continuation):
    fields = {'issue': data['issue'], 'previous': supplied}
    if continuation is not None:
        fields['continuation'] = continuation
    return canonical(fields)


def _receive_join(store, key, envelope, stop, request, fingerprint,
                  supplied, continuation):
    split = envelope.split
    existing = store.find_receipt(envelope.issue_id)

    if continuation is None:
        tails = [split['left'][-1], split['right'][-1]]
        if supplied is None:
            return 202, {'state': 'waiting_predecessor',
                         'previous_station': tails[0],
                         'previous_stations': tails}
        branch, receipt = valid_branch_tail(key, envelope, supplied)
        other_branch = 'right' if branch == 'left' else 'left'
        token = issue_continuation(key, envelope, branch, receipt)
        return 202, {'state': 'waiting_predecessor',
                     'previous_station': split[other_branch][-1],
                     'continuation': token}

    held = read_continuation(key, envelope, continuation)
    if supplied is None:
        missing_branch = 'right' if held['branch'] == 'left' else 'left'
        return 202, {'state': 'waiting_predecessor',
                     'previous_station': split[missing_branch][-1]}
    supplied_branch, supplied_receipt = valid_branch_tail(key, envelope, supplied)
    if held['branch'] == supplied_branch:
        raise ApiError(409, 'different_branch_required', branch=supplied_branch)

    if held['branch'] == 'left':
        left_receipt, right_receipt = held['receipt'], supplied_receipt
    else:
        left_receipt, right_receipt = supplied_receipt, held['receipt']
    previous_ids = {
        'left': left_receipt.receipt_id,
        'right': right_receipt.receipt_id,
    }

    if existing is None:
        sequence = store.next_receipt_sequence()
        receipt = make_receipt(key, envelope, stop, sequence, None, previous_ids)
        store.append_receipt(receipt, envelope.stations[-1])
    else:
        receipt = existing.receipt
        if receipt.previous_id is not None or receipt.previous_ids != previous_ids:
            raise ApiError(409, 'receipt_predecessor_conflict')

    store.bind_request(envelope.round_id, request, envelope.issue_id, fingerprint)
    return 200, build_receive_response(envelope, receipt)


def receive_issue(store, key, data):
    station = require_id(data.get('station'), 'station')
    if station != store.station:
        raise ApiError(409, 'wrong_station', station=store.station)
    request = require_id(data.get('request'), 'request')
    envelope = decode_envelope(data.get('issue'))
    if not verify_envelope(key, envelope):
        raise ApiError(409, 'invalid_issue_proof')
    supplied = data.get('previous')
    continuation = data.get('continuation')
    if continuation is not None and not isinstance(continuation, str):
        raise ApiError(400, 'invalid_continuation', field='continuation')
    fingerprint = _fingerprint(data, supplied, continuation)
    round_id = envelope.round_id

    with store.write_transaction():
        binding = store.find_request(round_id, request)
        if binding is not None:
            if binding.fingerprint != fingerprint:
                raise ApiError(409, 'receipt_request_conflict', request=request)
            stored = store.find_receipt(binding.issue_id)
            return 200, build_receive_response(envelope, stored.receipt)

        view = get_station_round(store.db, station, round_id)
        stop = require_fixed_stop(view, envelope)

        if envelope.split is not None and station == envelope.split['join']:
            return _receive_join(store, key, envelope, stop, request, fingerprint,
                                 supplied, continuation)

        predecessor = check_predecessor(key, envelope, stop, supplied)
        if not predecessor.ready:
            return 202, {'state': 'waiting_predecessor', 'previous_station': predecessor.station}

        stored = store.find_receipt(envelope.issue_id)
        if stored is None:
            sequence = store.next_receipt_sequence()
            receipt = make_receipt(key, envelope, stop, sequence, predecessor.receipt_id)
            if envelope.split is not None and station == envelope.split['start']:
                destination = None
            elif envelope.split is not None:
                destination = onward_station(envelope, station)
            else:
                destination = next_station(stop)
            stored = store.append_receipt(receipt, destination)
        elif stored.receipt.previous_id != predecessor.receipt_id:
            raise ApiError(409, 'receipt_predecessor_conflict')
        store.bind_request(round_id, request, envelope.issue_id, fingerprint)
        return 200, build_receive_response(envelope, stored.receipt)
