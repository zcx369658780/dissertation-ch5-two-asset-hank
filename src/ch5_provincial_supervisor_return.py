"""Bind two offline supervisor returns to one durable provincial reservation."""


def main(_argv=None):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")


if __name__ == "__main__":
    main()

import os
from pathlib import Path

import ch5_provincial_scheduler as scheduler

wire = scheduler.wire
supervision = scheduler.supervision
accounting = scheduler.accounting
_require = wire._require
SCHEMA = "CH5_PROVINCIAL_OFFLINE_SUPERVISOR_RETURN_V1"
SCOPE = "PROVINCIAL_OFFLINE_SUPERVISOR_RETURN_INTAKE"
SCHEDULER_SHA = "13aa180fc0803fb867d52b4dc94d309fcd96db95664a44e6a9bcfb34d7c68e09"
SUPERVISOR_SHA = "7a0cc357db4b5e0fbbbc20733f196ea09235288e14d91fba94b6db3ec9e5d13b"
CLASSIFIER_SHA = "01ae007b793e22f10fea8ad848589617f10afd4cb7bee584b1404182d9fb240d"
RUNTIME_SHA = "7bbf1943b7ade2b6964c083795c53404f655c4f656aaca867a97352ca6aefbd4"
RESULT_FIELDS = set((
    "point_id child_pid supervisor_pid start_monotonic_ns end_monotonic_ns started_at_utc exited_at_utc "
    "exit_code terminated_at_deadline termination_requested_utc termination deadline_seconds deadline_absolute_ns "
    "deadline_source remaining_at_start_ns deadline_reached_monotonic_ns termination_completed_monotonic_ns "
    "cleanup_completed_monotonic_ns measured_seconds cleanup protection protection_failure supervisor_error "
    "process_identity process_identity_path topology evidence_path evidence_events"
).split())


def _sources(preparation):
    scheduler._binding(preparation)
    _require(wire._sha(Path(scheduler.__file__).read_bytes()) == SCHEDULER_SHA,
             "ACCEPTED_SCHEDULER_SOURCE_CHANGED")
    _require(preparation.runtime_manifest_sha256 == RUNTIME_SHA
             and wire._sha(preparation.supervisor_source) == SUPERVISOR_SHA
             and accounting._read(Path(preparation.supervisor_path)) == preparation.supervisor_source,
             "ORIGINAL_SUPERVISOR_BINDING_MISMATCH")
    path = Path(preparation.supervisor_path).parent.parent / "dispatch/point_settlement.py"
    source = accounting._read(path)
    _require(wire._sha(source) == CLASSIFIER_SHA, "ORIGINAL_CLASSIFIER_SOURCE_MISMATCH")
    namespace = dict(__name__="_provincial_offline_return_classifier", __file__=str(path))
    exec(compile(source, str(path), "exec", dont_inherit=True), namespace)
    identity = dict(schema=SCHEMA, scope=SCOPE, preparation_sha256=preparation.preparation_sha256,
                    bridge_source_sha256=wire._sha(Path(__file__).read_bytes()), scheduler_source_sha256=SCHEDULER_SHA,
                    supervisor_source_sha256=SUPERVISOR_SHA, classifier_source_sha256=CLASSIFIER_SHA,
                    runtime_manifest_sha256=RUNTIME_SHA)
    return identity, namespace["classify_return"]


def encode_offline_supervisor_return(attempt, *, layer, spec, result, worker_record):
    _require(type(attempt) is supervision.PreparedSupervisedAttempt and attempt.runtime_admitted is False
             and attempt.scope == supervision.SCOPE, "UNADMITTED_SUPERVISED_ATTEMPT_REQUIRED")
    _require(layer in ("outer", "worker"), "SUPERVISOR_LAYER_REQUIRED")
    identity, _classifier = _sources(attempt.preparation)
    body = dict(identity, attempt_sha256=attempt.attempt_sha256, origin_index=attempt.origin.binding.origin_index,
                retry_index=attempt.accounting.retry_index, layer=layer, spec=spec, result=result, worker_record=worker_record)
    return wire._canonical(body)


def _decode(raw, expected_sha256, identity, attempt, layer):
    wire._bytes(raw)
    _require(wire._sha(raw) == wire._digest(expected_sha256), "SUPERVISOR_RETURN_DIGEST_MISMATCH")
    body = wire._json(raw)
    _require(type(body) is dict and set(body) == set(identity) | {
        "attempt_sha256", "origin_index", "retry_index", "layer", "spec", "result", "worker_record"}
        and raw == wire._canonical(body), "EXACT_CANONICAL_SUPERVISOR_RETURN_REQUIRED")
    expected = dict(identity, attempt_sha256=attempt.attempt_sha256, origin_index=attempt.origin.binding.origin_index,
                    retry_index=attempt.accounting.retry_index, layer=layer)
    _require(all(wire._canonical(body[key]) == wire._canonical(value) for key, value in expected.items()),
             "SUPERVISOR_RETURN_RESERVATION_BINDING_MISMATCH")
    spec = body["spec"]
    _require(type(spec) is dict and type(spec.get("argv")) is list
             and type(spec.get("evidence_path")) is str, "ORIGINAL_SUPERVISOR_SPEC_REQUIRED")
    expected_spec = supervision.build_supervisor_spec(attempt, layer=layer, argv=tuple(spec["argv"]),
        cwd=spec.get("cwd", ""), output_dir=Path(spec["evidence_path"]).parent, now_ns=attempt.created_ns)
    _require(wire._canonical(spec) == wire._canonical(expected_spec), "SUPERVISOR_RETURN_SPEC_MISMATCH")
    result = body["result"]
    _require(type(result) is dict and set(result) == RESULT_FIELDS, "EXACT_ORIGINAL_SUPERVISOR_RESULT_REQUIRED")
    for key in ("point_id", "deadline_seconds", "deadline_absolute_ns", "deadline_source", "topology", "evidence_path"):
        _require(wire._canonical(result[key]) == wire._canonical(spec[key]), "SUPERVISOR_RESULT_SPEC_BINDING_MISMATCH")
    _require(result["process_identity_path"] == spec["identity_path"], "SUPERVISOR_IDENTITY_PATH_MISMATCH")
    for key in ("start_monotonic_ns", "end_monotonic_ns"):
        _require(result[key] is None or type(result[key]) is int and result[key] > 0, "SUPERVISOR_INTEGER_CLOCK_REQUIRED")
    _require(result["exit_code"] is None or type(result["exit_code"]) is int, "SUPERVISOR_EXIT_CODE_TYPE_INVALID")
    _require(type(result["terminated_at_deadline"]) is bool, "SUPERVISOR_DEADLINE_BOOLEAN_REQUIRED")
    _require(result["termination"] is None or type(result["termination"]) is dict,
             "SUPERVISOR_TERMINATION_OBJECT_REQUIRED")
    _require(type(result["evidence_events"]) is list and all(type(value) is str for value in result["evidence_events"]),
             "SUPERVISOR_EVENT_LIST_REQUIRED")
    for key in ("cleanup", "protection"):
        _require(result[key] is None or type(result[key]) is dict, "SUPERVISOR_EVIDENCE_OBJECT_REQUIRED")
    cleanup, protection = result["cleanup"] or {}, result["protection"] or {}
    for value in (cleanup.get("verified"), protection.get("ok")):
        _require(value is None or type(value) is bool, "SUPERVISOR_EVIDENCE_BOOLEAN_REQUIRED")
    if cleanup.get("verified") is True:
        _require(protection.get("ok") is True and cleanup.get("protection_ok") is True and cleanup.get("successful_cleanup") is True
                 and type(cleanup.get("active_processes_after")) is int and cleanup["active_processes_after"] == 0
                 and cleanup.get("child_alive_after") is False and cleanup.get("errors") == [],
                 "SUPERVISOR_CLEANUP_CONTRADICTION")
    if protection.get("ok") is True:
        process = result["process_identity"]
        _require(type(process) is dict and type(process.get("pid")) is int and process["pid"] > 0
                 and type(process.get("creation_time_100ns")) is int and process["creation_time_100ns"] > 0
                 and type(result["child_pid"]) is int and process["pid"] == result["child_pid"]
                 and all(protection.get(key) is True for key in ("create_suspended", "assigned", "resumed"))
                 and protection.get("errors") == [], "SUPERVISOR_PROTECTION_CONTRADICTION")
    worker = body["worker_record"]
    _require(worker is None or type(worker) is dict and type(worker.get("status")) is str,
             "SUPERVISOR_WORKER_RECORD_INVALID")
    return body


def _extracted(attempt, outer, worker, classify, retryable):
    bodies = (outer, worker)
    results = [body["result"] for body in bodies]
    classifications = [classify(body["worker_record"], body["result"]) for body in bodies]
    category = next((item["class_"] for item in classifications if item["class_"] != "numeric"), "numeric")
    if category == "numeric":
        passed = all(body["worker_record"]["status"] in ("STUB_WIRING_PASS", "ACTUAL_PHASES_COMPLETE") for body in bodies)
        outcome = "completed" if passed else "numeric_failure"
    else:
        outcome = "orchestration_abort" if category == "budget_or_limit" else category
    outer_start, outer_end = (outer["result"][key] for key in ("start_monotonic_ns", "end_monotonic_ns"))
    inner_start, inner_end = (worker["result"][key] for key in ("start_monotonic_ns", "end_monotonic_ns"))
    clocks = (outer_start, outer_end, inner_start, inner_end)
    consistent = (all(value is not None for value in clocks)
                  and attempt.created_ns <= outer_start <= inner_start <= inner_end <= outer_end <= attempt.outer_deadline_ns
                  and inner_end <= attempt.worker_deadline_ns)
    cleanup_verified = all((result["cleanup"] or {}).get("verified") is True for result in results)
    exit_observed = all(type(result["exit_code"]) is int and result["end_monotonic_ns"] is not None
                        and (not result["terminated_at_deadline"] or (result["termination"] or {}).get("confirmed_exit") is True)
                        for result in results)
    _require(not retryable or outcome == "numeric_failure" and consistent and cleanup_verified and exit_observed,
             "SUPERVISOR_RETURN_RETRY_EVIDENCE_INVALID")
    evidence = dict(outcome=outcome, started_ns=outer_start if consistent else None,
                    ended_ns=outer_end if consistent else None, exit_observed=exit_observed,
                    cleanup_verified=cleanup_verified)
    return evidence, classifications, consistent


def _retain(directory, receipt_sha, outer_raw, worker_raw, receipt_raw):
    parent = directory / "supervisor_returns"
    parent.mkdir(exist_ok=True)
    accounting._directory(parent)
    destination = parent / receipt_sha
    destination.mkdir(exist_ok=True)
    accounting._directory(destination)
    for name, raw in (("outer.json", outer_raw), ("worker.json", worker_raw), ("RECEIPT.json", receipt_raw)):
        path = destination / name
        if os.path.lexists(path):
            _require(accounting._read(path) == raw, "SUPERVISOR_RETURN_ARCHIVE_CONFLICT")
        else:
            accounting._atomic_write(path, raw)


def settle_offline_supervisor_returns(directory, preparation, attempt_sha256, *, outer_raw, expected_outer_sha256,
                                     worker_raw, expected_worker_sha256, retryable=False):
    """Retain bound synthetic evidence, then call the accepted idempotent settlement."""
    _require(type(retryable) is bool, "EXPLICIT_OFFLINE_RETRY_BOOLEAN_REQUIRED")
    wire._digest(attempt_sha256)
    document = scheduler.read_offline_schedule(directory, preparation)
    row = next((row for row in document["rows"] if row["attempt_sha256"] == attempt_sha256), None)
    _require(row is not None, "OFFLINE_RESERVATION_NOT_FOUND")
    attempt = supervision.prepare_supervised_attempt(preparation, row["origin_index"],
        supervision.AttemptAccounting(row["attempt_index"], row["accounted_before_ns"], row["retry_index"]),
        now_ns=row["created_ns"], settlement_margin_ns=row["settlement_margin_ns"])
    _require(attempt.attempt_sha256 == attempt_sha256, "OFFLINE_ATTEMPT_DIGEST_MISMATCH")
    identity, classifier = _sources(preparation)
    outer = _decode(outer_raw, expected_outer_sha256, identity, attempt, "outer")
    worker = _decode(worker_raw, expected_worker_sha256, identity, attempt, "worker")
    evidence, classifications, consistent = _extracted(attempt, outer, worker, classifier, retryable)
    receipt = dict(identity, attempt_sha256=attempt_sha256, outer_sha256=expected_outer_sha256,
                   worker_sha256=expected_worker_sha256, classifications=classifications, timing_consistent=consistent,
                   retryable=retryable, settlement=evidence, runtime_admitted=False, worker_record_authenticated=False)
    raw = wire._canonical(receipt)
    receipt_sha = wire._sha(raw)
    evidence["evidence_sha256"] = receipt_sha
    if row["status"] == "CONSUMED":
        _require(row["settlement"] == evidence and row["retryable"] == retryable, "OFFLINE_CONFLICTING_SETTLEMENT")
    _retain(Path(directory), receipt_sha, outer_raw, worker_raw, raw)
    result = scheduler.settle_offline_scheduled_attempt(directory, preparation, attempt_sha256,
                                                       retryable=retryable, **evidence)
    return dict(ledger=result, receipt_sha256=receipt_sha, classifications=classifications,
                timing_consistent=consistent, scope=SCOPE, runtime_admitted=False)


def execute_return_bound_provincial_attempt(_attempt, **_arguments):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")
