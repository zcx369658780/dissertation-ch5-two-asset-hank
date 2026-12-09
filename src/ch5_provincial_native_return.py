"""Settle retained native engineering returns against a separate replay ledger."""
from pathlib import Path

import ch5_provincial_launch_handshake as launch

intake = launch.intake
artifacts = launch.producer.artifacts
scheduler = intake.scheduler
wire = intake.wire
_require = wire._require
_equal = artifacts._equal

LEDGER_SCOPE = "NATIVE_ENGINEERING_RETURN_REPLAY"
SCHEMA = "CH5_NATIVE_ENGINEERING_RETURN_RECEIPT_V1"
IDENTITY_SOURCE = "HELD_PROCESS_HANDLE_GETPROCESSTIMES"
LAYERS = ("outer", "worker")
RECORD_NAMES = {"outer": "CONTROLLER_RECORD.json", "worker": "WORKER_ENGINEERING_RECORD.json"}


def _replay_attempt(directory, preparation, attempt_sha256):
    wire._digest(attempt_sha256)
    ledger = scheduler.read_offline_schedule(directory, preparation)
    _require(ledger["scope_id"] == LEDGER_SCOPE and len(ledger["rows"]) == 1,
             "DEDICATED_NATIVE_ENGINEERING_REPLAY_LEDGER_REQUIRED")
    row = ledger["rows"][0]
    _require(row["attempt_sha256"] == attempt_sha256 and row["origin_index"] == 0
             and row["attempt_index"] == row["accounted_before_ns"] == row["retry_index"] == 0,
             "NATIVE_ENGINEERING_RESERVATION_MISMATCH")
    attempt = intake.supervision.prepare_supervised_attempt(preparation, row["origin_index"],
        intake.supervision.AttemptAccounting(0, 0), now_ns=row["created_ns"],
        settlement_margin_ns=row["settlement_margin_ns"])
    _require(attempt.attempt_sha256 == attempt_sha256, "NATIVE_ENGINEERING_RESERVATION_MISMATCH")
    return row, attempt


def _read_layer(layer, body, declared, descriptors, directory):
    _require(type(descriptors) is dict and set(descriptors) == {
        "events", "identity", "worker_record", "exit_identity", "result"}, "EXACT_NATIVE_LAYER_FILES_REQUIRED")
    spec, result, record = (body[k] for k in ("spec", "result", "worker_record"))
    expected_identity = dict(declared, source=IDENTITY_SOURCE)
    _equal(result["process_identity"], expected_identity, "NATIVE_SUPERVISOR_IDENTITY_MISMATCH")
    _equal(result["child_pid"], declared["pid"], "NATIVE_SUPERVISOR_PID_MISMATCH")
    _require(type(record) is dict and record.get("status") == "STUB_WIRING_PASS"
             and record.get("runtime_admitted") is False and type(record.get("scientific_calls")) is int
             and record["scientific_calls"] == 0 and record.get("attempt_sha256") == body["attempt_sha256"],
             "NATIVE_ENGINEERING_WORKER_RECORD_REQUIRED")
    if layer == "worker":
        flags = (*intake.supervision.initial.run_plan.FALSE_FLAGS[2:], "complete_runtime_dependency_closure")
        _require(all(record.get(flag) is False for flag in flags), "NATIVE_ENGINEERING_WORKER_FLAGS_REQUIRED")
    _equal(record.get("process_identity"), declared, "NATIVE_WORKER_ECHO_IDENTITY_MISMATCH")
    path = Path(spec["evidence_path"])
    base = path.parent
    _require(not base.is_relative_to(directory) and not directory.is_relative_to(base),
             "NATIVE_RETURN_AND_REPLAY_DIRECTORIES_MUST_BE_SEPARATE")
    expected_paths = dict(events=path, identity=Path(spec["identity_path"]),
        worker_record=base / RECORD_NAMES[layer], exit_identity=base / "EXIT_IDENTITY.json",
        result=base / "SUPERVISOR_RESULT.json")
    metadata, raws = {}, {}
    for key, expected in expected_paths.items():
        metadata[key], raws[key] = artifacts._snapshot(descriptors[key], expected_path=str(expected))
    _equal(wire._json(raws["identity"]), expected_identity, "NATIVE_IDENTITY_FILE_MISMATCH")
    _equal(wire._json(raws["result"]), result, "NATIVE_ORIGINAL_RESULT_MISMATCH")
    _equal(wire._json(raws["worker_record"]), record, "NATIVE_ORIGINAL_WORKER_RECORD_MISMATCH")
    exited = wire._json(raws["exit_identity"])
    _require(type(exited) is dict and set(exited) == {*declared, "exit_time_100ns", "retained_handle_closed"}
             and exited["retained_handle_closed"] is True
             and type(exited["exit_time_100ns"]) is int
             and exited["exit_time_100ns"] > declared["creation_time_100ns"], "NATIVE_RETAINED_EXIT_REQUIRED")
    _equal({key: exited[key] for key in declared}, declared, "NATIVE_RETAINED_EXIT_IDENTITY_MISMATCH")
    stream = artifacts._events(raws["events"], body)
    return metadata, raws, stream, exited


def _phase_window(attempt, outer, worker, phase_raw, inner_record_sha256):
    outer_result, inner_result = outer["result"], worker["result"]
    controller_record, worker_record = outer["worker_record"], worker["worker_record"]
    _equal(inner_result["supervisor_pid"], outer_result["child_pid"], "NATIVE_CONTROLLER_PID_MISMATCH")
    _equal(controller_record.get("worker_pid"), inner_result["child_pid"], "NATIVE_CONTROLLER_WORKER_PID_MISMATCH")
    _equal(controller_record.get("worker_record_sha256"), inner_record_sha256, "NATIVE_CONTROLLER_WORKER_DIGEST_MISMATCH")
    _equal(worker_record.get("origin_index"), attempt.origin.binding.origin_index, "NATIVE_PROGRESS_ORIGIN_MISMATCH")
    _equal(worker_record.get("origin_execution_sha256"), attempt.origin.execution_sha256, "NATIVE_PROGRESS_ORIGIN_MISMATCH")
    _equal(worker_record.get("request_count"), len(attempt.preparation.execution.plan.requests),
           "NATIVE_PROGRESS_ORIGIN_MISMATCH")
    _require(phase_raw.endswith(b"\n"), "NATIVE_PHASE_PROGRESS_INCOMPLETE")
    header, *rows = [wire._json(line) for line in phase_raw.splitlines()]
    phases = intake.supervision.initial.executor.PHASES
    expected_events = []
    for phase in phases:
        expected_events.extend((("ATTEMPT", phase), ("RETURN", phase)))
        if phase == "hjb":
            expected_events.append(("HJB_STATE", None))
    expected_events.append(("PHASES_COMPLETE", None))
    _require(type(header) is dict and header.get("schema") == "CH5_WORKER_PHASE_PROGRESS_V1"
             and header.get("point_id") == attempt.attempt_sha256
             and all(type(row) is dict for row in rows)
             and [(row.get("event"), row.get("phase")) for row in rows] == expected_events,
             "NATIVE_PHASE_PROGRESS_SEQUENCE_MISMATCH")
    _equal(header.get("pid"), inner_result["child_pid"], "NATIVE_PROGRESS_PID_MISMATCH")
    _equal(header.get("deadline_monotonic_ns"), attempt.worker_deadline_ns, "NATIVE_PROGRESS_DEADLINE_MISMATCH")
    _equal(worker_record.get("phase_calls"), list(phases), "NATIVE_PHASE_CALLS_MISMATCH")
    _equal(worker_record.get("progress_events"), len(rows), "NATIVE_PHASE_EVENT_COUNT_MISMATCH")
    _equal(worker_record.get("progress_sha256"), wire._sha(phase_raw), "NATIVE_PHASE_PROGRESS_DIGEST_MISMATCH")
    _require(all(type(row.get("seq")) is int and row["seq"] == index
                 and row.get("point_id") == attempt.attempt_sha256 for index, row in enumerate(rows)),
             "NATIVE_PHASE_EVENT_IDENTITY_MISMATCH")
    _equal(rows[-1].get("scientific_call_count"), 0, "NATIVE_PHASE_SCIENTIFIC_CALLS")
    _equal(rows[-1].get("phases"), dict.fromkeys(phases, "RETURNED"), "NATIVE_PHASE_TERMINAL_STATES_MISMATCH")
    phase_times = [row.get("monotonic_ns") for row in rows]
    times = [outer_result["start_monotonic_ns"], controller_record.get("ack_ns"),
             inner_result["start_monotonic_ns"], *phase_times,
             inner_result["end_monotonic_ns"], inner_result["cleanup_completed_monotonic_ns"],
             outer_result["end_monotonic_ns"], outer_result["cleanup_completed_monotonic_ns"]]
    _require(all(type(t) is int and attempt.created_ns <= t <= attempt.outer_deadline_ns for t in times)
             and times == sorted(times)
             and inner_result["end_monotonic_ns"] <= attempt.worker_deadline_ns, "NATIVE_PHASE_WINDOW_MISMATCH")
    return dict(events=len(rows), start_monotonic_ns=phase_times[0], end_monotonic_ns=phase_times[-1])


def settle_native_engineering_returns(directory, preparation, attempt_sha256, *,
        proof_raw, expected_proof_sha256, outer_raw, expected_outer_sha256,
        worker_raw, expected_worker_sha256, artifact_files, phase_progress):
    """Bind two-field ticket claims to original three-field native engineering evidence."""
    directory = Path(directory)
    row, attempt = _replay_attempt(directory, preparation, attempt_sha256)
    proof, ticket_raw = launch._proof(proof_raw, expected_proof_sha256, attempt)
    identity, classify = intake._sources(preparation)
    bodies = [intake._decode(raw, digest, identity, attempt, layer) for raw, digest, layer in (
        (outer_raw, expected_outer_sha256, "outer"), (worker_raw, expected_worker_sha256, "worker"))]
    evidence, classifications, consistent = intake._extracted(attempt, *bodies, classify, False)
    _require(consistent and evidence["outcome"] == "completed" and evidence["exit_observed"]
             and evidence["cleanup_verified"], "NATIVE_ENGINEERING_COMPLETED_RETURN_REQUIRED")
    _require(type(artifact_files) is dict and set(artifact_files) == set(LAYERS), "EXACT_TWO_NATIVE_LAYERS_REQUIRED")
    contents = dict(launch_proof=proof_raw, ticket=ticket_raw, input_outer=outer_raw, input_worker=worker_raw)
    snapshots, streams, exits = {}, {}, {}
    for layer, body in zip(LAYERS, bodies, strict=True):
        snapshots[layer], raws, streams[layer], exits[layer] = _read_layer(
            layer, body, proof["ticket"]["processes"][layer], artifact_files[layer], directory)
        contents.update({f"{layer}_{key}": raw for key, raw in raws.items()})
    path = Path(bodies[1]["spec"]["evidence_path"]).parent / "PHASE_PROGRESS.jsonl"
    progress_meta, progress_raw = artifacts._snapshot(phase_progress, expected_path=str(path))
    progress = _phase_window(attempt, *bodies, progress_raw, snapshots["worker"]["worker_record"]["sha256"])
    _require(exits["outer"]["creation_time_100ns"] <= exits["worker"]["creation_time_100ns"]
             < exits["worker"]["exit_time_100ns"] <= exits["outer"]["exit_time_100ns"],
             "NATIVE_RETAINED_EXIT_WINDOW_MISMATCH")
    receipt = dict(schema=SCHEMA, scope=LEDGER_SCOPE, attempt_sha256=attempt_sha256,
        preparation_sha256=preparation.preparation_sha256,
        adapter_sha256=wire._sha(Path(__file__).read_bytes()), launch_proof_sha256=expected_proof_sha256,
        ticket_sha256=proof["ticket_sha256"], envelope_sha256=dict(outer=expected_outer_sha256, worker=expected_worker_sha256),
        original_identities={layer: body["result"]["process_identity"]
                             for layer, body in zip(LAYERS, bodies, strict=True)},
        ticket_identities=proof["ticket"]["processes"], exits=exits, files=snapshots,
        streams=streams, phase_progress=dict(progress_meta, **progress), classifications=classifications,
        settlement=dict(evidence), producer_authenticated=False, runtime_admitted=False,
        trusted_delivery=False, scientific_worker_launched=False, complete_runtime_dependency_closure=False,
        scientific_calls=0, **dict.fromkeys(intake.supervision.initial.run_plan.FALSE_FLAGS[2:], False))
    receipt_raw = wire._canonical(receipt)
    receipt_sha256 = wire._sha(receipt_raw)
    evidence["evidence_sha256"] = receipt_sha256
    if row["status"] == "CONSUMED":
        _equal(row["settlement"], evidence, "NATIVE_ENGINEERING_CONFLICTING_SETTLEMENT")
    contents.update(phase_progress=progress_raw, **{"NATIVE_RECEIPT.json": receipt_raw})
    artifacts._retain(directory, receipt_sha256, contents)
    ledger = scheduler.settle_offline_scheduled_attempt(directory, preparation, attempt_sha256, **evidence)
    return dict(ledger=ledger, receipt_sha256=receipt_sha256, retained_native_return_consistent=True,
                producer_authenticated=False, runtime_admitted=False)
