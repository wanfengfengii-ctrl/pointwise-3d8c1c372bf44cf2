from dataclasses import dataclass
from typing import Optional

from relay_core import ApiError
from routes.topology import predecessor_station
from stations.receipt_proofs import decode_receipt, verify_receipt


@dataclass(frozen=True)
class PredecessorDecision:
    ready: bool
    receipt_id: Optional[str]
    station: Optional[str]


def check_predecessor(key, envelope, stop, supplied):
    expected_station = predecessor_station(envelope, stop.station)
    if expected_station is None:
        if supplied is not None:
            raise ApiError(409, 'unexpected_predecessor')
        return PredecessorDecision(True, None, None)
    if supplied is None:
        return PredecessorDecision(False, None, expected_station)
    receipt = decode_receipt(supplied)
    expected_position = envelope.stations.index(expected_station) + 1
    if (not verify_receipt(key, receipt)
            or receipt.issue_id != envelope.issue_id
            or receipt.round_id != envelope.round_id
            or receipt.route != envelope.route or receipt.version != envelope.version
            or receipt.station != expected_station or receipt.position != expected_position):
        raise ApiError(409, 'wrong_predecessor', station=expected_station)
    return PredecessorDecision(True, receipt.receipt_id, expected_station)
