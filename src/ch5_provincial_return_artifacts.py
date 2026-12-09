"""Snapshot and cross-check offline worker records and supervisor event files."""


def main(_argv=None):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")


if __name__ == "__main__":
    main()

import copy
import os
from pathlib import Path

import ch5_provincial_supervisor_return as intake

wire = intake.wire
accounting = intake.accounting
_require = wire._require
SCHEMA = "CH5_PROVINCIAL_OFFLINE_RETURN_ARTIFACT_PROOF_V1"
SCOPE = "PROVINCIAL_OFFLINE_RETURN_ARTIFACT_CONSISTENCY"
INTAKE_SHA = "73dd3b093daba316ec00143c9b9850a94d26aa1ad1a1367af47155e579b86c5b"
BINDING_FIELD = "_offline_artifact_binding"
EVENT_FIELDS = {"event", "at_utc", "monotonic_ns", "point_id"}


def _equal(actual, expected, code):
    _require(wire._canonical(actual) == wire._canonical(expected), code)


def _snapshot(descriptor, *, expected_path=None, allow_absence=False):
    _require(type(descriptor) is dict and set(descriptor) == {"path", "sha256"}
             and type(descriptor["path"]) is str, "EXACT_RETURN_ARTIFACT_DESCRIPTOR_REQUIRED")
    path = Path(descriptor["path"])
    _require(path.is_absolute() and ".." not in path.parts, "ABSOLUTE_RETURN_ARTIFACT_PATH_REQUIRED")
    _require(expected_path is None or str(path) == expected_path, "RETURN_ARTIFACT_PATH_BINDING_MISMATCH")
    if descriptor["sha256"] is None:
        _require(allow_absence, "RETURN_ARTIFACT_ABSENCE_NOT_ALLOWED")
        accounting._directory(path.parent)
        _require(not os.path.lexists(path), "RETURN_ARTIFACT_EXPECTED_ABSENT")
        return dict(path=str(path), exists=False, byte_count=0, sha256=None), None
    digest = wire._digest(descriptor["sha256"])
    before = intake.supervision._regular_path(path)
    raw = path.read_bytes()
    after = intake.supervision._regular_path(path)
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
    _require(all(getattr(before, field) == getattr(after, field) for field in fields)
             and len(raw) == after.st_size, "RETURN_ARTIFACT_CHANGED_DURING_READ")
    _require(wire._sha(raw) == digest, "RETURN_ARTIFACT_DIGEST_MISMATCH")
    return dict(path=str(path), exists=True, byte_count=len(raw), sha256=digest), raw


def _cleanup_event(row, result):
    cleanup = {key: value for key, value in row.items() if key not in EVENT_FIELDS}
    expected = copy.deepcopy(cleanup)
    old_errors, new_errors = cleanup.get("errors"), result["cleanup"].get("errors")
    _require(type(old_errors) is list and type(new_errors) is list
             and new_errors[:len(old_errors)] == old_errors, "RETURN_CLEANUP_EVENT_ERRORS_MISMATCH")
    appended = new_errors[len(old_errors):]
    _require(len(appended) <= 2, "RETURN_CLEANUP_EVENT_ERRORS_MISMATCH")
    close_kinds = []
    for error in appended:
        _require(type(error) is str, "RETURN_CLEANUP_EVENT_ERRORS_MISMATCH")
        if error.startswith("JOB_CLOSE_ERROR:"):
            close_kinds.append(0)
            expected.update(verified=False, successful_cleanup=False)
        else:
            _require(error.startswith("PROCESS_HANDLE_CLOSE_ERROR:"), "RETURN_CLEANUP_EVENT_ERRORS_MISMATCH")
            close_kinds.append(1)
            expected["verified"] = False
        expected["errors"].append(error)
    _require(close_kinds == sorted(set(close_kinds)), "RETURN_CLEANUP_EVENT_ERRORS_MISMATCH")
    _equal(expected, result["cleanup"], "RETURN_CLEANUP_EVENT_MISMATCH")


def _failure_events(rows, result, spec):
    for row in rows:
        name = row["event"]
        if name == "PROTECTION_FAILED":
            failure = result["protection_failure"] or {}
            _equal(row.get("child_pid"), result["child_pid"], "RETURN_FAILURE_EVENT_MISMATCH")
            _equal(row.get("stage"), failure.get("stage"), "RETURN_FAILURE_EVENT_MISMATCH")
            detail = {"PROCESS_RESUME_FAILED": "NT_RESUME_PROCESS_FAILED",
                      "JOB_ASSIGNMENT_FAILED": "ASSIGN_PROCESS_TO_JOB_FAILED"}.get(failure.get("detail"), failure.get("detail"))
            _equal(row.get("detail"), detail, "RETURN_FAILURE_EVENT_MISMATCH")
        elif name == "SUPERVISOR_ERROR":
            _equal(row.get("stage"), result["protection"].get("stage"), "RETURN_ERROR_EVENT_MISMATCH")
            _equal(row.get("detail"), result["supervisor_error"], "RETURN_ERROR_EVENT_MISMATCH")
        elif name == "DEADLINE_REACHED":
            _equal(row.get("child_pid"), result["child_pid"], "RETURN_DEADLINE_EVENT_MISMATCH")
            _equal(row.get("deadline_monotonic_ns"), spec["deadline_absolute_ns"], "RETURN_DEADLINE_EVENT_MISMATCH")
            reached = result["deadline_reached_monotonic_ns"]
            _require(type(reached) is int, "RETURN_DEADLINE_EVENT_MISMATCH")
            _equal(row.get("remaining_ns"), spec["deadline_absolute_ns"] - reached, "RETURN_DEADLINE_EVENT_MISMATCH")
            if row.get("expired_before_execution") is True:
                _equal((result["protection_failure"] or {}).get("detail"),
                       "DEADLINE_ABSOLUTE_ALREADY_PASSED_AT_START", "RETURN_DEADLINE_EVENT_MISMATCH")
            else:
                _require(result["terminated_at_deadline"] is True, "RETURN_DEADLINE_EVENT_MISMATCH")
                _equal(row.get("deadline_source"), result["deadline_source"], "RETURN_DEADLINE_EVENT_MISMATCH")
                _equal(row.get("deadline_reached_monotonic_ns"), reached, "RETURN_DEADLINE_EVENT_MISMATCH")
        elif name == "TERMINATION_COMPLETED":
            termination = result["termination"] or {}
            for key in ("child_pid", "exit_code", "termination_completed_monotonic_ns"):
                _equal(row.get(key), result[key], "RETURN_TERMINATION_EVENT_MISMATCH")
            _equal(row.get("method"), termination.get("method"), "RETURN_TERMINATION_EVENT_MISMATCH")
            _equal(row.get("latency_ns"), result["termination_completed_monotonic_ns"] - result["deadline_reached_monotonic_ns"],
                   "RETURN_TERMINATION_EVENT_MISMATCH")


def _events(raw, body):
    lines = raw.splitlines()
    _require(bool(lines) and all(line.strip() for line in lines), "COMPLETE_RETURN_EVENT_STREAM_REQUIRED")
    rows = [wire._json(line) for line in lines]
    for row in rows:
        _require(type(row) is dict and EVENT_FIELDS <= set(row) and type(row["event"]) is str
                 and bool(row["event"]) and type(row["at_utc"]) is str
                 and type(row["monotonic_ns"]) is int and row["monotonic_ns"] > 0
                 and row["point_id"] == body["attempt_sha256"], "RETURN_EVENT_IDENTITY_OR_TYPE_MISMATCH")
    _require(all(left["monotonic_ns"] <= right["monotonic_ns"] for left, right in zip(rows, rows[1:])),
             "RETURN_EVENT_CLOCK_ORDER_MISMATCH")
    result, spec = body["result"], body["spec"]
    names = [row["event"] for row in rows]
    _require(set(names) <= {"SUPERVISOR_STARTED", "CHILD_EXITED", "CLEANUP", "SUPERVISOR_FINAL",
                            "PROTECTION_FAILED", "SUPERVISOR_ERROR", "DEADLINE_REACHED", "TERMINATION_COMPLETED"},
             "RETURN_UNKNOWN_EVENT")
    _equal(names, result["evidence_events"] + ["SUPERVISOR_FINAL"], "RETURN_EVENT_SEQUENCE_MISMATCH")
    _require(names.count("SUPERVISOR_FINAL") == names.count("CLEANUP") == 1
             and all(names.count(name) == 1 for name in set(names))
             and names[-2:] == ["CLEANUP", "SUPERVISOR_FINAL"],
             "RETURN_EVENT_CARDINALITY_MISMATCH")
    if "SUPERVISOR_STARTED" in names and "CHILD_EXITED" in names:
        _require(names.index("SUPERVISOR_STARTED") < names.index("CHILD_EXITED"), "RETURN_EVENT_SEQUENCE_MISMATCH")
    if result["terminated_at_deadline"]:
        sequence = ["SUPERVISOR_STARTED", "DEADLINE_REACHED", "TERMINATION_COMPLETED", "CHILD_EXITED"]
        _require(names[:-2] == sequence, "RETURN_DEADLINE_EVENT_SEQUENCE_MISMATCH")
    elif result["protection_failure"] is not None:
        event = "DEADLINE_REACHED" if result["protection_failure"].get("stage") == "DEADLINE_ABSOLUTE" else "PROTECTION_FAILED"
        _require(names[:-2] == [event], "RETURN_FAILURE_EVENT_SEQUENCE_MISMATCH")
    final = {key: value for key, value in rows[-1].items() if key not in EVENT_FIELDS | {"ok"}}
    if result["protection_failure"] is not None:
        # The original writer emits FINAL before clearing these three result fields.
        final.update(start_monotonic_ns=None, started_at_utc=None, measured_seconds=None)
    expected = {key: value for key, value in result.items() if key not in {"cleanup", "evidence_events", "point_id"}}
    _equal(final, expected, "RETURN_FINAL_EVENT_MISMATCH")
    _require(type(result["cleanup"]) is dict and type(result["protection"]) is dict,
             "RETURN_COMPLETE_CLEANUP_AND_PROTECTION_REQUIRED")
    _equal(rows[-1].get("ok"), bool(result["protection"].get("ok") and result["cleanup"].get("verified")),
           "RETURN_FINAL_OK_MISMATCH")
    cleanup = next(row for row in rows if row["event"] == "CLEANUP")
    _cleanup_event(cleanup, result)
    started = next((row for row in rows if row["event"] == "SUPERVISOR_STARTED"), None)
    exited = next((row for row in rows if row["event"] == "CHILD_EXITED"), None)
    if result["protection"]["ok"] is True:
        _require(started is not None and exited is not None, "RETURN_EXECUTED_SEGMENT_EVENTS_REQUIRED")
    if started is not None:
        for key in ("child_pid", "supervisor_pid", "start_monotonic_ns", "started_at_utc", "deadline_seconds",
                    "process_identity", "topology", "deadline_absolute_ns", "deadline_source", "remaining_at_start_ns"):
            _equal(started.get(key), result[key], "RETURN_START_EVENT_MISMATCH")
        _equal(started.get("job_limits"), dict(limit_flags=8456, process_memory_limit_bytes=spec["memory_limit_bytes"],
                                              active_process_limit=spec["active_process_limit"]), "RETURN_EVENT_JOB_LIMIT_MISMATCH")
        _require(started.get("job_assigned") is True, "RETURN_START_ASSIGNMENT_MISSING")
        _equal(started.get("protection"), dict(create_suspended=True, assigned=True, resumed=True, stage="RUNNING"),
               "RETURN_START_PROTECTION_MISMATCH")
    if exited is not None:
        for key in ("child_pid", "end_monotonic_ns", "exited_at_utc", "exit_code"):
            _equal(exited.get(key), result[key], "RETURN_EXIT_EVENT_MISMATCH")
        _equal(exited.get("how"), "DEADLINE_TERMINATION" if result["terminated_at_deadline"] else "NATURAL",
               "RETURN_EXIT_KIND_MISMATCH")
    _failure_events(rows, result, spec)
    return dict(event_count=len(rows), events=names, first_ns=rows[0]["monotonic_ns"], last_ns=rows[-1]["monotonic_ns"])


def _retain(directory, proof_sha256, contents):
    root = directory / "return_artifacts"
    root.mkdir(exist_ok=True)
    accounting._directory(root)
    destination = root / proof_sha256
    destination.mkdir(exist_ok=True)
    accounting._directory(destination)
    for name, raw in contents.items():
        path = destination / name
        if os.path.lexists(path):
            _require(accounting._read(path) == raw, "RETURN_ARTIFACT_ARCHIVE_CONFLICT")
        else:
            accounting._atomic_write(path, raw)


def settle_offline_return_artifacts(directory, preparation, attempt_sha256, *, outer_raw, expected_outer_sha256,
                                    worker_raw, expected_worker_sha256, artifact_files, retryable=False):
    _require(wire._sha(Path(intake.__file__).read_bytes()) == INTAKE_SHA, "ACCEPTED_RETURN_INTAKE_SOURCE_CHANGED")
    _require(type(retryable) is bool, "EXPLICIT_OFFLINE_RETRY_BOOLEAN_REQUIRED")
    _require(type(artifact_files) is dict and set(artifact_files) == {"outer", "worker"}, "EXACT_TWO_LAYER_ARTIFACTS_REQUIRED")
    document = intake.scheduler.read_offline_schedule(directory, preparation)
    row = next((row for row in document["rows"] if row["attempt_sha256"] == attempt_sha256), None)
    _require(row is not None, "OFFLINE_RESERVATION_NOT_FOUND")
    attempt = intake.supervision.prepare_supervised_attempt(preparation, row["origin_index"],
        intake.supervision.AttemptAccounting(row["attempt_index"], row["accounted_before_ns"], row["retry_index"]),
        now_ns=row["created_ns"], settlement_margin_ns=row["settlement_margin_ns"])
    _require(attempt.attempt_sha256 == attempt_sha256, "OFFLINE_ATTEMPT_DIGEST_MISMATCH")
    identity, classifier = intake._sources(preparation)
    bodies = [intake._decode(raw, digest, identity, attempt, layer) for raw, digest, layer in
              ((outer_raw, expected_outer_sha256, "outer"), (worker_raw, expected_worker_sha256, "worker"))]
    intake._extracted(attempt, *bodies, classifier, retryable)
    snapshots, streams, contents = {}, {}, dict(input_outer=outer_raw, input_worker=worker_raw)
    for layer, body in zip(("outer", "worker"), bodies):
        supplied = artifact_files[layer]
        _require(type(supplied) is dict and set(supplied) == {"events", "identity", "worker_record"},
                 "EXACT_LAYER_ARTIFACT_FILES_REQUIRED")
        record = body["worker_record"]
        _require(type(record) is dict and BINDING_FIELD not in record, "PLAIN_OFFLINE_WORKER_RECORD_REQUIRED")
        snapshots[layer] = {}
        raws = {}
        bound_paths = dict(events=body["spec"]["evidence_path"], identity=body["spec"]["identity_path"])
        for role in ("events", "identity", "worker_record"):
            metadata, raw = _snapshot(supplied[role], expected_path=bound_paths.get(role),
                                      allow_absence=role == "identity" and body["result"]["process_identity"] is None)
            snapshots[layer][role], raws[role] = metadata, raw
            if raw is not None:
                contents[layer + "_" + role] = raw
        _equal(wire._json(raws["worker_record"]), record, "RETURN_WORKER_FILE_MISMATCH")
        actual_identity = None if raws["identity"] is None else wire._json(raws["identity"])
        _equal(actual_identity, body["result"]["process_identity"], "RETURN_IDENTITY_FILE_MISMATCH")
        streams[layer] = _events(raws["events"], body)
    proof = dict(schema=SCHEMA, scope=SCOPE, preparation_sha256=preparation.preparation_sha256,
                 attempt_sha256=attempt_sha256, source_sha256=wire._sha(Path(__file__).read_bytes()),
                 intake_source_sha256=INTAKE_SHA, original_outer_sha256=expected_outer_sha256,
                 original_worker_sha256=expected_worker_sha256, files=snapshots, streams=streams, retryable=retryable,
                 worker_record_file_consistent=True, event_file_contents_consistent=True,
                 producer_authenticated=False, runtime_admitted=False)
    proof_raw = wire._canonical(proof)
    proof_sha = wire._sha(proof_raw)
    derived = copy.deepcopy(bodies)
    for layer, body in zip(("outer", "worker"), derived):
        body["worker_record"][BINDING_FIELD] = dict(schema=SCHEMA, scope=SCOPE, layer=layer,
            proof_sha256=proof_sha, worker_record_file_consistent=True, event_file_contents_consistent=True,
            producer_authenticated=False)
    contents["ARTIFACT_PROOF.json"] = proof_raw
    _retain(Path(directory), proof_sha, contents)
    derived_raw = [wire._canonical(body) for body in derived]
    result = intake.settle_offline_supervisor_returns(directory, preparation, attempt_sha256,
        outer_raw=derived_raw[0], expected_outer_sha256=wire._sha(derived_raw[0]),
        worker_raw=derived_raw[1], expected_worker_sha256=wire._sha(derived_raw[1]), retryable=retryable)
    return dict(result, artifact_proof_sha256=proof_sha, worker_record_file_consistent=True,
                event_file_contents_consistent=True, producer_authenticated=False)


def execute_artifact_bound_provincial_attempt(_attempt, **_arguments):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")
