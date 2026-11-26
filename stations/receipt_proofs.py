from dataclasses import asdict, dataclass
from typing import Optional

from relay_core import ApiError, authentic, require_id, seal


@dataclass(frozen=True)
class StationReceipt:
    receipt_id: str
    issue_id: str
    round_id: str
    route: str
    version: str
    station: str
    position: int
    sequence: int
    previous_id: Optional[str]
    proof: str
    previous_ids: Optional[dict] = None


def make_receipt(key, envelope, stop, sequence, previous_id, previous_ids=None):
    fields = {
        'receipt_id': f'{stop.station}:{sequence}',
        'issue_id': envelope.issue_id,
        'round_id': envelope.round_id,
        'route': envelope.route,
        'version': envelope.version,
        'station': stop.station,
        'position': stop.position,
        'sequence': sequence,
        'previous_id': previous_id,
    }
    if previous_ids is not None:
        fields['previous_ids'] = previous_ids
    return decode_receipt(seal(key, 'receipt', fields))


def encode_receipt(receipt):
    record = asdict(receipt)
    if record.get('previous_ids') is None:
        record.pop('previous_ids', None)
    return record


def decode_receipt(record):
    try:
        receipt = StationReceipt(**record)
        for name in ('round_id', 'route', 'version', 'station'):
            require_id(getattr(receipt, name), name)
        if (type(receipt.position) is not int or receipt.position < 1
                or type(receipt.sequence) is not int or receipt.sequence < 1
                or receipt.receipt_id != f'{receipt.station}:{receipt.sequence}'
                or not isinstance(receipt.issue_id, str)
                or (receipt.previous_id is not None and not isinstance(receipt.previous_id, str))
                or (receipt.previous_ids is not None and (
                    not isinstance(receipt.previous_ids, dict)
                    or set(receipt.previous_ids) != {'left', 'right'}
                    or not all(isinstance(value, str) and value for value in receipt.previous_ids.values())))
                or not isinstance(receipt.proof, str)):
            raise ValueError('invalid receipt fields')
        return receipt
    except (ApiError, TypeError, ValueError) as exc:
        raise ApiError(409, 'invalid_receipt') from exc


def verify_receipt(key, receipt):
    return authentic(key, 'receipt', encode_receipt(receipt))
