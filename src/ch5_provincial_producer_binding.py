"""Bind offline launch expectations to two source-bound producer records."""


def main(_argv=None):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")


if __name__ == "__main__":
    main()

import copy
import os
from pathlib import Path

import ch5_provincial_return_artifacts as artifacts

intake = artifacts.intake
wire = intake.wire
_require = wire._require
SCHEMA = "CH5_PROVINCIAL_OFFLINE_PRODUCER_TICKET_V1"
SCOPE = "PROVINCIAL_OFFLINE_PRODUCER_BINDING_PREPARATION"
BINDING_FIELD = "_offline_producer_binding"
ARTIFACTS_SHA = "e47e8692c41b95e5823f5b2e17fb607081a222e60a3e12480cd9cf8203cf8a84"
FIELDS = set(("schema scope producer_source_sha256 artifacts_source_sha256 preparation_sha256 "
              "attempt_sha256 origin_index retry_index nonce processes producer_authenticated runtime_admitted").split())


def _sources():
    _require(wire._sha(Path(artifacts.__file__).read_bytes()) == ARTIFACTS_SHA,
             "ACCEPTED_ARTIFACT_INTAKE_SOURCE_CHANGED")
    return dict(schema=SCHEMA, scope=SCOPE, producer_source_sha256=wire._sha(Path(__file__).read_bytes()),
                artifacts_source_sha256=ARTIFACTS_SHA, producer_authenticated=False, runtime_admitted=False)


def _processes(processes):
    _require(type(processes) is dict and set(processes) == {"outer", "worker"}, "EXACT_PRODUCER_PROCESS_PAIR_REQUIRED")
    for process in processes.values():
        _require(type(process) is dict and set(process) == {"pid", "creation_time_100ns"}
                 and all(type(value) is int and value > 0 for value in process.values()),
                 "EXACT_POSITIVE_PRODUCER_PROCESS_IDENTITY_REQUIRED")
    _require(processes["outer"]["pid"] != processes["worker"]["pid"], "DISTINCT_LAYER_PROCESS_IDS_REQUIRED")


def encode_offline_producer_ticket(attempt, *, outer_identity, worker_identity, nonce):
    _require(type(attempt) is intake.supervision.PreparedSupervisedAttempt
             and attempt.scope == intake.supervision.SCOPE and attempt.runtime_admitted is False,
             "UNADMITTED_SUPERVISED_ATTEMPT_REQUIRED")
    intake._sources(attempt.preparation)
    processes = dict(outer=outer_identity, worker=worker_identity)
    _processes(processes)
    wire._digest(nonce)
    body = dict(_sources(), preparation_sha256=attempt.preparation.preparation_sha256,
                attempt_sha256=attempt.attempt_sha256, origin_index=attempt.origin.binding.origin_index,
                retry_index=attempt.accounting.retry_index, nonce=nonce, processes=processes)
    return wire._canonical(body)


def _ticket(raw, expected_sha256, attempt=None):
    wire._bytes(raw)
    _require(wire._sha(raw) == wire._digest(expected_sha256), "PRODUCER_TICKET_DIGEST_MISMATCH")
    body = wire._json(raw)
    _require(type(body) is dict and set(body) == FIELDS and raw == wire._canonical(body),
             "EXACT_CANONICAL_PRODUCER_TICKET_REQUIRED")
    for key, value in _sources().items():
        artifacts._equal(body[key], value, "PRODUCER_TICKET_SOURCE_OR_SCOPE_MISMATCH")
    for key in ("preparation_sha256", "attempt_sha256", "nonce"):
        wire._digest(body[key])
    _require(type(body["origin_index"]) is int and 0 <= body["origin_index"] < 31
             and type(body["retry_index"]) is int and body["retry_index"] >= 0,
             "PRODUCER_TICKET_ORIGIN_OR_RETRY_INVALID")
    _processes(body["processes"])
    if attempt is not None:
        expected = dict(preparation_sha256=attempt.preparation.preparation_sha256,
                        attempt_sha256=attempt.attempt_sha256, origin_index=attempt.origin.binding.origin_index,
                        retry_index=attempt.accounting.retry_index)
        for key, value in expected.items():
            artifacts._equal(body[key], value, "PRODUCER_TICKET_RESERVATION_MISMATCH")
    return body


def _binding(ticket_sha256, layer):
    return dict(schema=SCHEMA, scope=SCOPE, layer=layer, ticket_sha256=ticket_sha256)


def bind_offline_producer_record(ticket_raw, expected_ticket_sha256, *, layer, record):
    """Add ticket metadata to a caller-supplied offline record without changing its status."""
    _ticket(ticket_raw, expected_ticket_sha256)
    _require(layer in ("outer", "worker"), "PRODUCER_LAYER_REQUIRED")
    _require(type(record) is dict and type(record.get("status")) is str
             and BINDING_FIELD not in record and artifacts.BINDING_FIELD not in record,
             "PLAIN_UNBOUND_PRODUCER_RECORD_REQUIRED")
    result = copy.deepcopy(record)
    result[BINDING_FIELD] = _binding(expected_ticket_sha256, layer)
    wire._canonical(result)
    return result


def _retain_ticket(directory, digest, raw):
    parent = Path(directory) / "producer_tickets"
    parent.mkdir(exist_ok=True)
    intake.accounting._directory(parent)
    target = parent / digest
    target.mkdir(exist_ok=True)
    intake.accounting._directory(target)
    path = target / "TICKET.json"
    if os.path.lexists(path):
        _require(intake.accounting._read(path) == raw, "PRODUCER_TICKET_ARCHIVE_CONFLICT")
    else:
        intake.accounting._atomic_write(path, raw)


def settle_offline_producer_returns(directory, preparation, attempt_sha256, *, ticket_raw, expected_ticket_sha256,
                                   outer_raw, expected_outer_sha256, worker_raw, expected_worker_sha256,
                                   artifact_files, retryable=False):
    """Check declared launch expectations, retain the ticket, then reuse artifact settlement."""
    _require(type(retryable) is bool, "EXPLICIT_OFFLINE_RETRY_BOOLEAN_REQUIRED")
    document = intake.scheduler.read_offline_schedule(directory, preparation)
    row = next((row for row in document["rows"] if row["attempt_sha256"] == attempt_sha256), None)
    _require(row is not None, "OFFLINE_RESERVATION_NOT_FOUND")
    attempt = intake.supervision.prepare_supervised_attempt(preparation, row["origin_index"],
        intake.supervision.AttemptAccounting(row["attempt_index"], row["accounted_before_ns"], row["retry_index"]),
        now_ns=row["created_ns"], settlement_margin_ns=row["settlement_margin_ns"])
    _require(attempt.attempt_sha256 == attempt_sha256, "OFFLINE_ATTEMPT_DIGEST_MISMATCH")
    ticket = _ticket(ticket_raw, expected_ticket_sha256, attempt)
    identity, _classifier = intake._sources(preparation)
    bodies = [intake._decode(raw, digest, identity, attempt, layer) for raw, digest, layer in
              ((outer_raw, expected_outer_sha256, "outer"), (worker_raw, expected_worker_sha256, "worker"))]
    for layer, body in zip(("outer", "worker"), bodies):
        record = body["worker_record"]
        _require(type(record) is dict and BINDING_FIELD in record, "PRODUCER_RECORD_TICKET_BINDING_REQUIRED")
        artifacts._equal(record[BINDING_FIELD], _binding(expected_ticket_sha256, layer), "PRODUCER_RECORD_TICKET_MISMATCH")
        artifacts._equal(body["result"]["process_identity"], ticket["processes"][layer], "PRODUCER_PROCESS_EXPECTATION_MISMATCH")
        artifacts._equal(body["result"]["child_pid"], ticket["processes"][layer]["pid"], "PRODUCER_CHILD_PID_MISMATCH")
    _retain_ticket(directory, expected_ticket_sha256, ticket_raw)
    result = artifacts.settle_offline_return_artifacts(directory, preparation, attempt_sha256,
        outer_raw=outer_raw, expected_outer_sha256=expected_outer_sha256,
        worker_raw=worker_raw, expected_worker_sha256=expected_worker_sha256,
        artifact_files=artifact_files, retryable=retryable)
    return dict(result, producer_ticket_sha256=expected_ticket_sha256, producer_ticket_bound=True,
                producer_authenticated=False, runtime_identity_observed=False)


def execute_producer_bound_provincial_attempt(_attempt, **_arguments):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")
