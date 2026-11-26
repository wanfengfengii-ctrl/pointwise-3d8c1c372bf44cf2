import argparse
import json
from http.client import RemoteDisconnected
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import check_project
from relay_core import authentic, seal
from tests.support import HttpGate, Site, TEST_KEY, resource


SAMPLE = Path(__file__).with_name("samples") / "split-relay.json"


def equal(actual, expected):
    if actual != expected:
        raise AssertionError(f"expected {expected!r}, got {actual!r}")


def expect(status, response):
    actual, body = response
    if actual != status:
        raise AssertionError(f"expected HTTP {status}, got {actual}: {body!r}")
    return body


def prepare(site, sample, *, split):
    draft = dict(sample["preview"])
    if not split:
        draft.pop("split")
        draft["stations"] = sample["stations"]
    for station in sample["stations"]:
        expect(200, site.office("POST", "/stations", {"station": station, "categories": [draft["category"]]}))
    preview = expect(200, site.office("POST", "/routes/preview", draft))
    equal(preview["stations"], sample["stations"])
    route_ref = sample["publish_as"]
    route = expect(201, site.office("POST", "/routes", {**draft, **route_ref}))
    route_path = "/routes/{route}/{version}".format(**route_ref)
    equal(expect(200, site.office("GET", route_path)), route)
    view = expect(201, site.office("POST", "/rounds", sample["open_round"]))
    for station in sample["stations"]:
        expect(200, site.station(station, "POST", "/station-rounds", {"station": station, "view": view}))


def issue(site, sample, request):
    return expect(200, site.office("POST", "/issues", {**sample["issue"], "request": request}))


def receive(site, station, order, request, previous=None, continuation=None, *, status=200):
    body = {"station": station, "issue": order, "request": request, "previous": previous}
    if continuation is not None:
        body["continuation"] = continuation
    return expect(status, site.station(station, "POST", "/receipts", body))


def close(site, sample, status=200):
    path = resource("rounds", sample["open_round"]["round"]) + "/close"
    return expect(status, site.office("POST", path, {}))


def linear_relay(site, sample):
    order = issue(site, sample, "linear-control")
    previous = None
    for station in sample["stations"]:
        previous = receive(site, station, order, "linear-control", previous)["receipt"]
    closed = close(site, sample)
    saved = expect(200, site.office("GET", resource("manifests", closed["manifest_id"])))
    equal([fact["station"] for fact in saved["issues"][0]["receipts"]], sample["stations"])
    print(json.dumps({"linear_control": saved}, ensure_ascii=False))


def split_relay(site, sample):
    first, second = (issue(site, sample, request) for request in ("first", "second"))
    equal(first["split"], sample["preview"]["split"])
    start = receive(site, "S", first, "start-first")
    equal(start["next_stations"], ["L", "R"])
    right = receive(site, "R", first, "right-first", start["receipt"])["receipt"]
    status_path = resource("issues", first["issue_id"])
    early = expect(200, site.office("GET", status_path))
    equal([fact["station"] for fact in early["receipts"]], ["S", "R"])
    equal(early["branches"], {"left": {"station": "L", "state": "missing"}, "right": None})
    site.stop_station("L")
    pending = expect(200, site.office("GET", status_path))
    equal(pending["branches"], {"left": {"station": "L", "state": "pending"}, "right": None})
    equal([fact["station"] for fact in pending["receipts"]], ["S", "R"])
    site.restart_station("L")

    site.stop_office()
    first_half = receive(site, "J", first, "half-first", right, status=202)
    token = first_half["continuation"]
    equal(isinstance(token, str) and bool(token), True)
    fact_path = resource("facts", first["issue_id"])
    expect(404, site.station("J", "GET", fact_path))
    site.restart_station("J")
    expect(404, site.station("J", "GET", fact_path))
    left = receive(site, "L", first, "left-first", start["receipt"])["receipt"]
    other_start = receive(site, "S", second, "start-second")["receipt"]
    other_left = receive(site, "L", second, "left-second", other_start)["receipt"]
    other_right = receive(site, "R", second, "right-second", other_start)["receipt"]
    other_token = receive(site, "J", second, "half-second", other_left, status=202)["continuation"]
    for supplied, continuation in ((right, token), (other_left, token), (left, other_token)):
        receive(site, "J", first, "finish-first", supplied, continuation, status=409)
    expect(404, site.station("J", "GET", fact_path))

    gate = site.station_gates["J"]
    dropped = gate.arm("drop", "POST", "/receipts")
    try:
        receive(site, "J", first, "finish-first", left, token)
    except RemoteDisconnected:
        pass
    else:
        raise AssertionError("the final join response was not dropped")
    equal(dropped.seen.is_set(), True)
    actual_join = expect(200, dropped.result)
    site.restart_station("J")
    joined = receive(site, "J", first, "finish-first", left, token)
    equal(joined, actual_join)
    equal(joined["next_station"], "T")
    fact = joined["receipt"]
    equal(fact["previous_ids"], {"left": left["receipt_id"], "right": right["receipt_id"]})
    equal(expect(200, site.station("J", "GET", fact_path))["receipt"], fact)
    receive(site, "J", second, "finish-first", other_right, other_token, status=409)
    other_join = receive(site, "J", second, "finish-second", other_right, other_token)["receipt"]
    equal(other_join["previous_ids"], {"left": other_left["receipt_id"], "right": other_right["receipt_id"]})
    receive(site, "T", second, "terminal-second", other_join)

    site.restart_office()
    waiting = close(site, sample, 202)
    unsettled = [(entry["issue"]["issue_id"], entry["next_station"]) for entry in waiting["unsettled"]]
    equal(unsettled, [(first["issue_id"], "T")])
    receive(site, "T", first, "terminal-first", fact)
    wrong = {**fact, "previous_ids": {**fact["previous_ids"], "left": other_left["receipt_id"]}}
    if authentic(TEST_KEY, "receipt", fact):
        wrong = seal(TEST_KEY, "receipt", {k: v for k, v in wrong.items() if k != "proof"})
    forward = gate.forward

    def substitute(method, path, body):
        if method == "GET" and path == fact_path:
            return 200, {"receipt": wrong}
        return forward(method, path, body)

    with patch.object(gate, "forward", side_effect=substitute):
        conflict = close(site, sample, 202)
        equal([(entry["state"], entry["next_station"]) for entry in conflict["unsettled"]], [("pending", "J")])

    closed = close(site, sample)
    manifest_path = resource("manifests", closed["manifest_id"])
    manifest = expect(200, site.office("GET", manifest_path))
    equal([entry["issue"]["issue_id"] for entry in manifest["issues"]], [first["issue_id"], second["issue_id"]])
    for entry, expected_join in zip(manifest["issues"], (fact, other_join)):
        equal([receipt["station"] for receipt in entry["receipts"]], sample["stations"])
        equal(next(receipt for receipt in entry["receipts"] if receipt["station"] == "J"), expected_join)
    site.restart_office()
    equal(expect(200, site.office("GET", manifest_path)), manifest)
    print(json.dumps({"right_ahead": early, "left_pending": pending, "join_half_status": 202,
                      "join": joined, "terminal_wait": waiting, "reopened_manifest": manifest}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("fixture", "verify", "demo"))
    mode = parser.parse_args().mode
    if mode == "verify" and check_project.main():
        return 1
    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    split = mode != "fixture"
    with TemporaryDirectory() as scratch:
        site = Site(Path(scratch))
        try:
            site.office_gate = HttpGate()
            for station in sample["stations"]:
                site.station_gates[station] = HttpGate()
                site.restart_station(station, key=TEST_KEY)
            site.restart_office(key=TEST_KEY, sample=True)
            prepare(site, sample, split=split)
            if split:
                split_relay(site, sample)
            else:
                linear_relay(site, sample)
        finally:
            site.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
