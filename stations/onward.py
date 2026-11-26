from dataclasses import dataclass
from typing import Optional

from routes.topology import onward_station, start_destinations
from stations.receipt_proofs import StationReceipt, encode_receipt


@dataclass(frozen=True)
class OnwardResult:
    receipt: StationReceipt
    next_station: Optional[str]

    def as_record(self):
        return {'receipt': encode_receipt(self.receipt), 'next_station': self.next_station}


def next_station(stop):
    if stop.position == len(stop.order):
        return None
    return stop.order[stop.position]


def build_onward_result(stored):
    return OnwardResult(stored.receipt, stored.next_station)


def build_receive_response(envelope, receipt):
    encoded = encode_receipt(receipt)
    destinations = start_destinations(envelope)
    if destinations is not None and receipt.station == envelope.split['start']:
        return {'receipt': encoded, 'next_stations': destinations}
    return {'receipt': encoded, 'next_station': onward_station(envelope, receipt.station)}
