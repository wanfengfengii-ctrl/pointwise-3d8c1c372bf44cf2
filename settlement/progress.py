from dataclasses import dataclass
from typing import Optional

from dispatch.envelopes import decode_envelope
from dispatch.issues import get_issue
from settlement.evidence import match_join_receipt, match_receipt
from settlement.export import get_manifest_for_round
from stations.receipt_proofs import encode_receipt


@dataclass(frozen=True)
class IssueProgress:
    issue: dict
    receipts: tuple[dict, ...]
    state: str
    next_station: Optional[str]
    branches: Optional[dict] = None

    def as_record(self):
        record = {'issue': self.issue, 'receipts': list(self.receipts),
                  'state': self.state, 'next_station': self.next_station}
        if self.branches is not None:
            record['branches'] = self.branches
        return record


def compute_linear_progress(key, reader, issue, envelope):
    verified = []
    previous_id = None
    for position, station in enumerate(envelope.stations, start=1):
        evidence = reader.read_receipt(station, envelope.issue_id)
        if evidence.state != 'obtained':
            return IssueProgress(issue, tuple(verified), evidence.state, station)
        receipt = evidence.receipt
        if not match_receipt(key, envelope, receipt, position, previous_id):
            return IssueProgress(issue, tuple(verified), 'pending', station)
        verified.append(encode_receipt(receipt))
        previous_id = receipt.receipt_id
    return IssueProgress(issue, tuple(verified), 'settled', None)


def _failure_state(evidence):
    return evidence.state if evidence.state != 'obtained' else 'pending'


def compute_split_progress(key, reader, issue, envelope):
    split = envelope.split
    issue_id = envelope.issue_id

    start_station = split['start']
    start_evidence = reader.read_receipt(start_station, issue_id)
    first_left = split['left'][0]
    first_right = split['right'][0]
    blocked_branches = {
        'left': {'station': first_left, 'state': 'pending'},
        'right': {'station': first_right, 'state': 'pending'},
    }
    if (start_evidence.state != 'obtained'
            or not match_receipt(key, envelope, start_evidence.receipt, 1, None)):
        return IssueProgress(issue, (), _failure_state(start_evidence),
                             start_station, blocked_branches)

    start_receipt = start_evidence.receipt
    verified = [encode_receipt(start_receipt)]
    branch_status = {}
    branch_receipts = {}

    for branch in ('left', 'right'):
        previous_id = start_receipt.receipt_id
        accepted = []
        status = None
        for station in split[branch]:
            position = envelope.stations.index(station) + 1
            evidence = reader.read_receipt(station, issue_id)
            if evidence.state != 'obtained':
                status = {'station': station, 'state': evidence.state}
                break
            receipt = evidence.receipt
            if not match_receipt(key, envelope, receipt, position, previous_id):
                status = {'station': station, 'state': 'pending'}
                break
            accepted.append(receipt)
            previous_id = receipt.receipt_id
        branch_status[branch] = status
        branch_receipts[branch] = accepted
        verified.extend(encode_receipt(receipt) for receipt in accepted)

    branches = {'left': branch_status['left'], 'right': branch_status['right']}
    first_failure = branch_status['left'] or branch_status['right']
    if first_failure is not None:
        return IssueProgress(issue, tuple(verified), first_failure['state'],
                             first_failure['station'], branches)

    left_tail = branch_receipts['left'][-1]
    right_tail = branch_receipts['right'][-1]

    join_station = split['join']
    join_position = envelope.stations.index(join_station) + 1
    join_evidence = reader.read_receipt(join_station, issue_id)
    if join_evidence.state != 'obtained':
        return IssueProgress(issue, tuple(verified), join_evidence.state,
                             join_station, branches)
    join_receipt = join_evidence.receipt
    if not match_join_receipt(key, envelope, join_receipt, join_position,
                              left_tail, right_tail):
        return IssueProgress(issue, tuple(verified), 'pending', join_station, branches)
    verified.append(encode_receipt(join_receipt))

    terminal_station = envelope.stations[-1]
    terminal_position = len(envelope.stations)
    terminal_evidence = reader.read_receipt(terminal_station, issue_id)
    if terminal_evidence.state != 'obtained':
        return IssueProgress(issue, tuple(verified), terminal_evidence.state,
                             terminal_station, branches)
    terminal_receipt = terminal_evidence.receipt
    if not match_receipt(key, envelope, terminal_receipt, terminal_position,
                         join_receipt.receipt_id):
        return IssueProgress(issue, tuple(verified), 'pending',
                             terminal_station, branches)
    verified.append(encode_receipt(terminal_receipt))

    return IssueProgress(issue, tuple(verified), 'settled', None, branches)


def compute_progress(key, reader, issue):
    envelope = decode_envelope(issue)
    if envelope.split is None:
        return compute_linear_progress(key, reader, issue, envelope)
    return compute_split_progress(key, reader, issue, envelope)


def get_issue_status(store, key, reader, issue_id):
    issue = get_issue(store, issue_id)
    saved = get_manifest_for_round(store.db, issue['round_id'])
    if saved is not None:
        return next(item for item in saved['issues'] if item['issue']['issue_id'] == issue_id)
    return compute_progress(key, reader, issue).as_record()
