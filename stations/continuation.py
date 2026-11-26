import base64
import binascii
import json

from relay_core import ApiError, authentic, canonical, seal
from stations.receipt_proofs import decode_receipt, encode_receipt, verify_receipt


PURPOSE = 'split-continuation'


def issue_continuation(key, envelope, branch, receipt):
    fields = {
        'format': 'split-continuation-v1',
        'issue_id': envelope.issue_id,
        'round_id': envelope.round_id,
        'route': envelope.route,
        'version': envelope.version,
        'branch': branch,
        'tail_station': receipt.station,
        'tail_receipt_id': receipt.receipt_id,
        'tail_receipt': encode_receipt(receipt),
    }
    sealed = seal(key, PURPOSE, fields)
    raw = canonical(sealed).encode('utf-8')
    return base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')


def read_continuation(key, envelope, token):
    if not isinstance(token, str) or not token:
        raise ApiError(409, 'invalid_continuation')
    padded = token + '=' * (-len(token) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(padded.encode('ascii')).decode('utf-8'))
    except (binascii.Error, UnicodeError, ValueError) as exc:
        raise ApiError(409, 'invalid_continuation') from exc
    if not isinstance(payload, dict) or not authentic(key, PURPOSE, payload):
        raise ApiError(409, 'invalid_continuation')

    receipt_value = payload.get('tail_receipt')
    try:
        receipt = decode_receipt(receipt_value)
    except ApiError as exc:
        raise ApiError(409, 'invalid_continuation') from exc
    if (not verify_receipt(key, receipt)
            or payload.get('format') != 'split-continuation-v1'
            or payload.get('branch') not in ('left', 'right')
            or payload.get('issue_id') != envelope.issue_id
            or payload.get('round_id') != envelope.round_id
            or payload.get('route') != envelope.route
            or payload.get('version') != envelope.version
            or payload.get('tail_station') != receipt.station
            or payload.get('tail_receipt_id') != receipt.receipt_id
            or receipt.issue_id != envelope.issue_id
            or receipt.round_id != envelope.round_id
            or receipt.route != envelope.route
            or receipt.version != envelope.version):
        raise ApiError(409, 'invalid_continuation')
    return {'branch': payload['branch'], 'receipt': receipt}
