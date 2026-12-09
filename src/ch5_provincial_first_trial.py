"""Bounded phase output writer for a prepared provincial household trial.

A caller must obtain the applicable scientific release and provide the real
supervised attempt before invoking the phase body with the original backend.
Preparation and the offline validator issue no release.
"""

import importlib
import os
from pathlib import Path
import time

import ch5_provincial_supervision as supervision
import ch5_provincial_worker_return as returns

wire = returns.wire
RECORD_FILE = "TRIAL_RESULT.json"
RETURN_FILE = "SUPPLIED_PHASE_RETURN.json"
PROGRESS_FILE = "PHASE_PROGRESS.jsonl"
MAX_RECORD_BYTES = 16 * 1024


def _new(path, raw, limit):
    wire._require(type(raw) is bytes and 0 < len(raw) <= limit, "FIRST_TRIAL_FILE_SIZE_LIMIT")
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    with path.open("rb") as stream:
        wire._require(stream.read(len(raw) + 1) == raw, "FIRST_TRIAL_FILE_READBACK_MISMATCH")


def _run_bound_phases(attempt, worker, backend, output, *, process_pid):
    """Run the unchanged phase driver and preserve its completed or stopped result."""
    wire._require(type(attempt) is supervision.PreparedSupervisedAttempt
                  and attempt.origin.binding.origin_index == 0
                  and type(worker) is returns.PreparedInitialPhaseWorker
                  and worker.origin is attempt.origin, "FIRST_TRIAL_SAME_BEIJING_REQUEST_REQUIRED")
    worker.check()
    executor = returns.initial.executor
    wire._require(type(backend) is executor._OriginalHABackend, "FIRST_TRIAL_ORIGINAL_BACKEND_REQUIRED")
    wire._require(type(process_pid) is int and process_pid == os.getpid(), "FIRST_TRIAL_CURRENT_PID_REQUIRED")
    output = Path(output)
    wire._require(output.is_absolute() and ".." not in output.parts, "FIRST_TRIAL_OUTPUT_PATH_REQUIRED")
    for parent in output.parents:
        wire._require(not getattr(parent.lstat(), "st_file_attributes", 0) & 1024,
                      "FIRST_TRIAL_OUTPUT_REPARSE_POINT")
    output.mkdir(exist_ok=False)
    progress_io = importlib.import_module(returns.definitions.MULTI + "outer_worker_phase_progress")
    evidence = importlib.import_module(returns.definitions.MULTI + "outer_b1_return_evidence")
    progress_path = output / PROGRESS_FILE
    progress = progress_io.PhaseProgressLog(progress_path, point_id=attempt.attempt_sha256,
        deadline_monotonic_ns=attempt.worker_deadline_ns, pid=process_pid)
    publication, failure = None, None
    try:
        reply, _ = executor._drive_origin_phases(backend, worker.origin.request, progress=progress)
        raw = returns.encode_initial_phase_return(worker, reply)
        progress._check_deadline()
        _new(output / RETURN_FILE, raw, wire.MAX_COMPONENT_BYTES)
        written_ns = time.monotonic_ns()
        progress._check_deadline()
        progress.completed()
        publication = dict(sha256=wire._sha(raw), byte_count=len(raw), written_ns=written_ns)
    except executor.PhaseSequenceStopped as stopped:
        failure = evidence.encode_failure(stopped)
    except progress_io.PhaseProgressError as stopped:
        # The driver finished, but the return was not published within the window.
        failure = dict(reason=str(stopped), reason_type=type(stopped).__name__,
                       phase_states=dict(progress.phases), hjb=progress.hjb)
    finally:
        if failure is not None:
            try:
                reason = failure["reason"]
                if len(reason) > 512:
                    failure.update(reason=reason[:512], reason_truncated=True,
                                   full_reason_sha256=wire._sha(reason.encode("utf-8", errors="backslashreplace")))
                progress.stopped(failure["reason"])
            finally:
                progress.close()
        else:
            progress.close()

    summary = progress_io.bounded_report(progress_path)
    record = dict(
        status="PHASES_COMPLETE" if failure is None else "PHASES_STOPPED",
        attempt_sha256=attempt.attempt_sha256, origin_execution_sha256=worker.origin.execution_sha256,
        origin_index=0, request_count=len(attempt.preparation.execution.plan.requests), process_pid=process_pid,
        phase_definitions_sha256=worker.phase_definitions_sha256, deadline_ns=attempt.worker_deadline_ns,
        progress_sha256=summary["bytes_sha256"], progress_events=summary["events"], supplied_return=publication,
        failure=failure, complete_runtime_dependency_closure=False,
        **dict.fromkeys(returns.initial.run_plan.FALSE_FLAGS, False),
    )
    _new(output / RECORD_FILE, wire._canonical(record), MAX_RECORD_BYTES)
    return record
