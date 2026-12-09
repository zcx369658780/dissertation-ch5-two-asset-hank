"""Finite supervisor specifications for the prepared provincial initial tasks."""


def main(_argv=None):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")


if __name__ == "__main__":
    main()

from dataclasses import dataclass, field
from fractions import Fraction
import math
from pathlib import Path, PurePosixPath
import struct

import ch5_provincial_initial_execution as initial
from ch5_two_asset_hank.multi_province.outer_runtime_guards import _regular_path

SCOPE = "PROVINCIAL_FINITE_SUPERVISION_PREPARATION"
RUNTIME_SCHEMA = "CH5_W04_REFERENCE_RUNTIME_SOURCE_SNAPSHOT_V1"
SUPERVISOR_PATH = "repair/supervisor.py"
NANOSECONDS = 1_000_000_000


def _nanoseconds(value):
    wire = initial.run_plan.wire
    wire._require(type(value) in (int, float) and value > 0
                  and (type(value) is int or math.isfinite(value)), "FINITE_SUPERVISION_SECONDS_REQUIRED")
    scaled = Fraction(value) * NANOSECONDS
    result = scaled.numerator // scaled.denominator
    wire._require(result > 0, "SUPERVISION_TIME_BELOW_CLOCK_RESOLUTION")
    try:
        seconds = result / NANOSECONDS
    except OverflowError as error:
        raise ValueError("SUPERVISION_SECONDS_NOT_REPRESENTABLE") from error
    wire._require(math.isfinite(seconds), "SUPERVISION_SECONDS_NOT_REPRESENTABLE")
    return result


def _runtime_source(root, raw, expected_sha256):
    wire = initial.run_plan.wire
    wire._bytes(raw)
    wire._require(wire._sha(raw) == wire._digest(expected_sha256), "SUPERVISOR_MANIFEST_DIGEST_MISMATCH")
    document = wire._json(raw)
    wire._require(type(document) is dict and document.get("schema") == RUNTIME_SCHEMA
                  and type(document.get("files")) is list and len(document["files"]) == 12,
                  "EXACT_REFERENCE_RUNTIME_SNAPSHOT_REQUIRED")
    root = Path(root)
    wire._require(root.is_absolute() and ".." not in root.parts, "ABSOLUTE_SUPERVISOR_ROOT_REQUIRED")
    paths, sources = set(), {}
    for row in document["files"]:
        wire._require(type(row) is dict and type(row.get("path")) is str, "RUNTIME_SOURCE_PATH_REQUIRED")
        name = row["path"]
        relative = PurePosixPath(name)
        wire._require(not relative.is_absolute() and str(relative) == name and ".." not in relative.parts
                      and "\\" not in name and ":" not in name and bool(relative.parts)
                      and relative.parts[0] in ("dispatch", "repair")
                      and relative.suffix == ".py" and name.casefold() not in paths, "RUNTIME_SOURCE_PATH_INVALID")
        paths.add(name.casefold())
        path = root.joinpath(*relative.parts)
        before = _regular_path(path)
        source = path.read_bytes()
        after = _regular_path(path)
        wire._require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
                      == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns), "RUNTIME_SOURCE_CHANGED_DURING_READ")
        wire._require(type(row.get("byte_count")) is int and len(source) == row["byte_count"]
                      and wire._sha(source) == wire._digest(row.get("sha256")), "SUPERVISOR_SOURCE_PIN_MISMATCH")
        sources[name] = source
    wire._require(SUPERVISOR_PATH in sources, "ORIGINAL_SUPERVISOR_SOURCE_REQUIRED")
    return str(root / SUPERVISOR_PATH), sources[SUPERVISOR_PATH]


@dataclass(frozen=True)
class PreparedProvincialSupervision:
    execution: initial.PreparedInitialProvincialExecution
    per_attempt_ns: int
    cumulative_ns: int
    supervisor_path: str
    supervisor_source: bytes
    runtime_manifest_sha256: str
    preparation_sha256: str
    scope: str = field(default=SCOPE, init=False)
    runtime_admitted: bool = field(default=False, init=False)


@dataclass(frozen=True)
class AttemptAccounting:
    attempt_index: int
    charged_ns: int
    retry_index: int = 0


@dataclass(frozen=True)
class PreparedSupervisedAttempt:
    preparation: PreparedProvincialSupervision
    origin: initial.PreparedInitialOriginExecution
    accounting: AttemptAccounting
    created_ns: int
    outer_deadline_ns: int
    worker_deadline_ns: int
    settlement_margin_ns: int
    attempt_sha256: str
    scope: str = field(default=SCOPE, init=False)
    runtime_admitted: bool = field(default=False, init=False)


def prepare_provincial_supervision(
    contract_raw, startup_raw, transport_raw, *, expected_supervision_source_sha256,
    runtime_root, runtime_manifest_raw, expected_runtime_manifest_sha256, **execution_arguments,
):
    """One receiving pass followed by a read-only runtime-source binding."""
    wire = initial.run_plan.wire
    wire._require(wire._sha(Path(__file__).read_bytes()) == wire._digest(expected_supervision_source_sha256),
                  "SUPERVISION_EXTENSION_SOURCE_MISMATCH")
    execution = initial.prepare_initial_provincial_execution(
        contract_raw, startup_raw, transport_raw, **execution_arguments)
    path, source = _runtime_source(runtime_root, runtime_manifest_raw, expected_runtime_manifest_sha256)
    limits = execution.plan.limits
    wire._require(limits.process_memory_bytes < 1 << (8 * struct.calcsize("P")),
                  "SUPERVISOR_MEMORY_LIMIT_NOT_REPRESENTABLE")
    summary = dict(scope=SCOPE, execution_sha256=execution.execution_sha256,
                   runtime_manifest_sha256=expected_runtime_manifest_sha256,
                   supervision_source_sha256=expected_supervision_source_sha256)
    return PreparedProvincialSupervision(execution, _nanoseconds(limits.per_attempt_seconds),
                                         _nanoseconds(limits.cumulative_seconds), path, source,
                                         expected_runtime_manifest_sha256, wire._sha(wire._canonical(summary)))


def prepare_supervised_attempt(preparation, origin_index, accounting, *, now_ns, settlement_margin_ns):
    """Bind total caps and one absolute clock origin for both supervisor layers.

    Accounting values describe a future verified ledger snapshot. This data
    function neither reserves an attempt nor grants permission to launch one.
    """
    wire = initial.run_plan.wire
    wire._require(type(preparation) is PreparedProvincialSupervision and preparation.scope == SCOPE
                  and preparation.runtime_admitted is False, "UNADMITTED_SUPERVISION_PREPARATION_REQUIRED")
    wire._require(type(accounting) is AttemptAccounting
                  and all(type(getattr(accounting, key)) is int and getattr(accounting, key) >= 0
                          for key in ("attempt_index", "charged_ns", "retry_index")), "EXPLICIT_ATTEMPT_ACCOUNTING_REQUIRED")
    limits = preparation.execution.plan.limits
    wire._require(accounting.attempt_index < limits.attempts, "FINITE_ATTEMPT_CAP_EXHAUSTED")
    wire._require(accounting.retry_index <= limits.automatic_retries
                  and accounting.retry_index <= accounting.attempt_index, "FINITE_RETRY_CAP_EXCEEDED")
    wire._require(type(origin_index) is int, "SELECTED_INITIAL_ORIGIN_REQUIRED")
    origin = next((item for item in preparation.execution.origins if item.binding.origin_index == origin_index), None)
    wire._require(origin is not None, "SELECTED_INITIAL_ORIGIN_REQUIRED")
    wire._require(type(now_ns) is int and now_ns > 0, "POSITIVE_MONOTONIC_CLOCK_REQUIRED")
    granted_ns = min(preparation.per_attempt_ns, preparation.cumulative_ns - accounting.charged_ns)
    wire._require(granted_ns > 0, "FINITE_CUMULATIVE_CAP_EXHAUSTED")
    wire._require(type(settlement_margin_ns) is int and 0 < settlement_margin_ns < granted_ns,
                  "SETTLEMENT_MARGIN_MUST_BE_INSIDE_GRANT")
    outer_ns = now_ns + granted_ns
    worker_ns = outer_ns - settlement_margin_ns
    summary = dict(scope=SCOPE, preparation_sha256=preparation.preparation_sha256,
                   origin_index=origin_index, attempt_index=accounting.attempt_index,
                   charged_ns=accounting.charged_ns, retry_index=accounting.retry_index,
                   created_ns=now_ns, outer_deadline_ns=outer_ns, worker_deadline_ns=worker_ns)
    return PreparedSupervisedAttempt(preparation, origin, accounting, now_ns, outer_ns, worker_ns,
                                     settlement_margin_ns, wire._sha(wire._canonical(summary)))


def build_supervisor_spec(attempt, *, layer, argv, cwd, output_dir, now_ns):
    """Build the original supervisor's input fields, preserving absolute deadlines."""
    wire = initial.run_plan.wire
    wire._require(type(attempt) is PreparedSupervisedAttempt and attempt.scope == SCOPE
                  and attempt.runtime_admitted is False, "UNADMITTED_SUPERVISED_ATTEMPT_REQUIRED")
    wire._require(layer in ("outer", "worker"), "SUPERVISOR_LAYER_REQUIRED")
    wire._require(type(now_ns) is int and attempt.created_ns <= now_ns < attempt.worker_deadline_ns,
                  "SHARED_DEADLINE_EXPIRED_BEFORE_SPEC")
    wire._require(type(argv) is tuple and bool(argv) and all(type(value) is str and value for value in argv),
                  "EXPLICIT_SUPERVISOR_ARGV_REQUIRED")
    cwd, output = Path(cwd), Path(output_dir)
    wire._require(cwd.is_absolute() and output.is_absolute() and ".." not in cwd.parts
                  and ".." not in output.parts, "ABSOLUTE_SUPERVISOR_PATHS_REQUIRED")
    deadline_ns = attempt.outer_deadline_ns if layer == "outer" else attempt.worker_deadline_ns
    limits = attempt.preparation.execution.plan.limits
    return dict(point_id=attempt.attempt_sha256, argv=list(argv), cwd=str(cwd),
                deadline_seconds=(deadline_ns - attempt.created_ns) / NANOSECONDS,
                deadline_absolute_ns=deadline_ns, deadline_source="PROVINCIAL_SHARED_ABSOLUTE_CLOCK",
                memory_limit_bytes=limits.process_memory_bytes, active_process_limit=2 if layer == "outer" else 1,
                detached=True, require_process_identity=True, topology="PROVINCIAL_" + layer.upper(),
                evidence_path=str(output / (layer + "_events.jsonl")),
                stdout_path=str(output / (layer + "_stdout.txt")), stderr_path=str(output / (layer + "_stderr.txt")),
                identity_path=str(output / (layer + "_identity.json")))


def execute_supervised_provincial_attempt(_attempt, **_arguments):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")
