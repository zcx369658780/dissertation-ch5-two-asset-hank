"""Settle a retained native engineering reply with its bound first-round payload."""

from pathlib import Path

import ch5_provincial_native_return as native
import ch5_provincial_worker_return as returns

wire = native.wire
artifacts = native.artifacts
_require = native._require
_equal = native._equal

SCHEMA = "CH5_NATIVE_SUPPLIED_PHASE_RETURN_RECEIPT_V1"
RETURN_FILE = "SUPPLIED_PHASE_RETURN.json"


def _phase_window(attempt, outer, worker, progress_raw, record_sha256):
    record = worker["worker_record"]
    phases = native.intake.supervision.initial.executor.PHASES
    # The fixture records five backend calls. The original driver constructs
    # the reply itself, so the sixth phase is checked in its progress stream.
    _equal(record.get("phase_calls"), list(phases[:-1]), "NATIVE_SUPPLIED_BACKEND_CALLS_MISMATCH")
    progress_view = dict(worker, worker_record=dict(record, phase_calls=list(phases)))
    return native._phase_window(attempt, outer, progress_view, progress_raw, record_sha256)


def _publication(outer, worker, progress_raw):
    controller, record = (body["worker_record"] for body in (outer, worker))
    publication = record.get("supplied_return")
    _require(type(publication) is dict and set(publication) == {"sha256", "byte_count", "written_ns"}
             and type(publication["byte_count"]) is int
             and 0 < publication["byte_count"] <= wire.MAX_COMPONENT_BYTES
             and type(publication["written_ns"]) is int and publication["written_ns"] > 0
             and "stop_reason" in record and record["stop_reason"] is None,
             "EXACT_NATIVE_SUPPLIED_RETURN_PUBLICATION_REQUIRED")
    wire._digest(publication["sha256"])
    _equal(controller.get("supplied_return"), publication, "NATIVE_SUPPLIED_RETURN_PUBLICATION_MISMATCH")
    result = worker["result"]
    lines = progress_raw.splitlines()
    first = wire._json(lines[1])["monotonic_ns"]
    last_phase, complete = (wire._json(line)["monotonic_ns"] for line in lines[-2:])
    ack = record.get("ack_ns")
    _require(type(ack) is int and result["start_monotonic_ns"] <= ack <= first <= last_phase
             <= publication["written_ns"] <= complete <= result["end_monotonic_ns"],
             "NATIVE_SUPPLIED_RETURN_PUBLICATION_WINDOW_MISMATCH")
    return publication


def _snapshot_return(descriptor, path, publication):
    _equal(descriptor, dict(path=str(path), sha256=publication["sha256"]),
           "NATIVE_SUPPLIED_RETURN_DESCRIPTOR_MISMATCH")
    before = native.intake.supervision._regular_path(path)
    size = publication["byte_count"]
    _require(before.st_size == size, "NATIVE_SUPPLIED_RETURN_FILE_SIZE_MISMATCH")
    with path.open("rb") as stream:
        raw = stream.read(size + 1)
    after = native.intake.supervision._regular_path(path)
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
    _require(len(raw) == size and all(getattr(before, key) == getattr(after, key) for key in fields),
             "NATIVE_SUPPLIED_RETURN_FILE_CHANGED")
    _require(wire._sha(raw) == publication["sha256"], "NATIVE_SUPPLIED_RETURN_FILE_DIGEST_MISMATCH")
    return raw


def settle_native_supplied_phase_return(directory, preparation, attempt_sha256, *,
        proof_raw, expected_proof_sha256, outer_raw, expected_outer_sha256,
        worker_raw, expected_worker_sha256, artifact_files, phase_progress, supplied_return, receiver):
    """Validate and retain the exact reply before consuming the engineering ledger row."""
    directory = Path(directory)
    row, attempt = native._replay_attempt(directory, preparation, attempt_sha256)
    _require(type(receiver) is returns.PreparedInitialPhaseWorker and receiver.origin is attempt.origin,
             "NATIVE_SUPPLIED_RETURN_SAME_RECEIVER_REQUIRED")
    proof, ticket_raw = native.launch._proof(proof_raw, expected_proof_sha256, attempt)
    identity, classify = native.intake._sources(preparation)
    outer, worker = [native.intake._decode(raw, digest, identity, attempt, layer) for raw, digest, layer in (
        (outer_raw, expected_outer_sha256, "outer"), (worker_raw, expected_worker_sha256, "worker"))]
    evidence, classifications, consistent = native.intake._extracted(attempt, outer, worker, classify, False)
    _require(consistent and evidence["outcome"] == "completed" and evidence["exit_observed"]
             and evidence["cleanup_verified"] and all(body["result"]["exit_code"] == 0
                                                       for body in (outer, worker)),
             "NATIVE_ENGINEERING_COMPLETED_RETURN_REQUIRED")
    _require(type(artifact_files) is dict and set(artifact_files) == set(native.LAYERS),
             "EXACT_TWO_NATIVE_LAYERS_REQUIRED")
    contents = dict(launch_proof=proof_raw, ticket=ticket_raw, input_outer=outer_raw, input_worker=worker_raw)
    snapshots, streams, exits = {}, {}, {}
    for layer, body in zip(native.LAYERS, (outer, worker), strict=True):
        snapshots[layer], raws, streams[layer], exits[layer] = native._read_layer(
            layer, body, proof["ticket"]["processes"][layer], artifact_files[layer], directory)
        contents.update({f"{layer}_{key}": raw for key, raw in raws.items()})
    _require(exits["outer"]["creation_time_100ns"] <= exits["worker"]["creation_time_100ns"]
             < exits["worker"]["exit_time_100ns"] <= exits["outer"]["exit_time_100ns"],
             "NATIVE_RETAINED_EXIT_WINDOW_MISMATCH")
    worker_directory = Path(worker["spec"]["evidence_path"]).parent
    progress_meta, progress_raw = artifacts._snapshot(phase_progress,
                                                      expected_path=str(worker_directory / "PHASE_PROGRESS.jsonl"))
    progress = _phase_window(attempt, outer, worker, progress_raw, snapshots["worker"]["worker_record"]["sha256"])
    publication = _publication(outer, worker, progress_raw)
    raw = _snapshot_return(supplied_return, worker_directory / RETURN_FILE, publication)
    reply = returns.decode_initial_phase_return(receiver, raw, expected_sha256=publication["sha256"])
    payload = dict(supplied_return, **{key: publication[key] for key in ("byte_count", "written_ns")},
                   origin_execution_sha256=receiver.origin.execution_sha256,
                   phase_definitions_sha256=receiver.phase_definitions_sha256,
                   snapshot_sha256=wire._json(raw)["snapshot_sha256"])
    _require(reply.request is receiver.origin.request, "NATIVE_SUPPLIED_RETURN_REQUEST_CHANGED")

    receipt = dict(schema=SCHEMA, scope=native.LEDGER_SCOPE, attempt_sha256=attempt_sha256,
        preparation_sha256=preparation.preparation_sha256,
        adapter_sha256=wire._sha(Path(__file__).read_bytes()),
        native_evidence_adapter_sha256=wire._sha(Path(native.__file__).read_bytes()),
        launch_proof_sha256=expected_proof_sha256, ticket_sha256=proof["ticket_sha256"],
        envelope_sha256=dict(outer=expected_outer_sha256, worker=expected_worker_sha256),
        original_identities={layer: body["result"]["process_identity"]
                             for layer, body in zip(native.LAYERS, (outer, worker), strict=True)},
        ticket_identities=proof["ticket"]["processes"], exits=exits, files=snapshots, streams=streams,
        phase_progress=dict(progress_meta, **progress), supplied_return=payload, classifications=classifications,
        settlement=dict(evidence), producer_authenticated=False, trusted_delivery=False,
        scientific_worker_launched=False, complete_runtime_dependency_closure=False, scientific_calls=0,
        **dict.fromkeys(returns.initial.run_plan.FALSE_FLAGS, False))
    receipt_raw = wire._canonical(receipt)
    receipt_sha256 = wire._sha(receipt_raw)
    evidence["evidence_sha256"] = receipt_sha256
    if row["status"] == "CONSUMED":
        _equal(row["settlement"], evidence, "NATIVE_ENGINEERING_CONFLICTING_SETTLEMENT")
    contents.update(phase_progress=progress_raw, **{RETURN_FILE: raw, "NATIVE_RECEIPT.json": receipt_raw})
    artifacts._retain(directory, receipt_sha256, contents)
    ledger = native.scheduler.settle_offline_scheduled_attempt(directory, preparation, attempt_sha256, **evidence)
    return dict(ledger=ledger, receipt_sha256=receipt_sha256, runtime_admitted=False)
