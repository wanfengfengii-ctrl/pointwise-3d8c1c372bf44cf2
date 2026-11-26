from dataclasses import dataclass
from typing import Optional

from relay_core import ApiError, require_id, require_list, require_object


@dataclass(frozen=True)
class SplitRoute:
    start: str
    left: tuple[str, ...]
    right: tuple[str, ...]
    join: str

    def as_record(self):
        return {
            'start': self.start,
            'left': list(self.left),
            'right': list(self.right),
            'join': self.join,
        }


@dataclass(frozen=True)
class RouteDraft:
    category: str
    stations: tuple[str, ...]
    terminal: str
    split: Optional[SplitRoute] = None


def _parse_split(value):
    value = require_object(value, 'split')
    start = require_id(value.get('start'), 'start')
    join = require_id(value.get('join'), 'join')
    left = require_list(value.get('left'), 'left')
    right = require_list(value.get('right'), 'right')
    return SplitRoute(
        start,
        tuple(require_id(station, 'station') for station in left),
        tuple(require_id(station, 'station') for station in right),
        join,
    )


def parse_route_draft(data):
    category = require_id(data.get('category'), 'category')
    terminal = require_id(data.get('terminal'), 'terminal')
    has_stations = 'stations' in data
    has_split = 'split' in data
    if has_stations and has_split:
        raise ApiError(400, 'route_form_conflict', fields=['stations', 'split'])
    if has_split:
        split = _parse_split(data.get('split'))
        stations = (split.start, *split.left, *split.right, split.join, terminal)
        return RouteDraft(category, stations, terminal, split)

    stations = require_list(data.get('stations'), 'stations')
    return RouteDraft(category, tuple(require_id(value, 'station') for value in stations), terminal)
