"""Durable, serial offline accounting for prepared provincial first attempts."""


def main(_argv=None):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")


if __name__ == "__main__":
    main()

from contextlib import contextmanager
import copy
import msvcrt
import os
from pathlib import Path
import stat
import uuid

import ch5_provincial_supervision as supervision

SCOPE = "PROVINCIAL_OFFLINE_SERIAL_ACCOUNTING"
SCHEMA = "CH5_PROVINCIAL_OFFLINE_LEDGER_V1"
wire = supervision.initial.run_plan.wire
_require = wire._require


def _directory(path):
    path = Path(path)
    _require(path.is_absolute() and ".." not in path.parts, "ABSOLUTE_LEDGER_DIRECTORY_REQUIRED")
    for ancestor in reversed((path, *path.parents)):
        info = ancestor.lstat()
        _require(stat.S_ISDIR(info.st_mode) and not info.st_file_attributes & 1024,
                 "LEDGER_DIRECTORY_REPARSE_OR_TYPE_INVALID")
    return path


def _read(path):
    supervision._regular_path(path)
    return path.read_bytes()


def _atomic_write(path, raw):
    """Adapt the reference flush/fsync/replace sequence with exclusive temp files."""
    _directory(path.parent)
    if os.path.lexists(path):
        supervision._regular_path(path)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


@contextmanager
def _transaction(directory):
    """Nonblocking byte-range lock. The OS releases it when a process exits."""
    directory = _directory(directory)
    path = directory / "transaction.lock"
    supervision._regular_path(path)
    with path.open("r+b") as stream:
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise ValueError("OFFLINE_LEDGER_TRANSACTION_BUSY") from error
        try:
            yield directory
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def _binding(preparation):
    _require(type(preparation) is supervision.PreparedProvincialSupervision
             and preparation.scope == supervision.SCOPE and preparation.runtime_admitted is False,
             "UNADMITTED_SUPERVISION_PREPARATION_REQUIRED")
    return dict(preparation_sha256=preparation.preparation_sha256,
                accounting_source_sha256=wire._sha(Path(__file__).read_bytes()),
                selected_origins=list(preparation.execution.plan.limits.selected_origins),
                attempts=preparation.execution.plan.limits.attempts,
                per_attempt_ns=preparation.per_attempt_ns, cumulative_ns=preparation.cumulative_ns)


def _settlement_charge(row, evidence):
    _require(type(evidence) is dict and set(evidence) == {
        "outcome", "started_ns", "ended_ns", "exit_observed", "cleanup_verified", "evidence_sha256"},
        "EXACT_OFFLINE_SETTLEMENT_REQUIRED")
    _require(evidence["outcome"] in ("completed", "numeric_failure", "orchestration_abort", "cleanup",
                                    "protection", "source_or_input", "interrupted"), "OFFLINE_OUTCOME_REQUIRED")
    _require(type(evidence["exit_observed"]) is bool and type(evidence["cleanup_verified"]) is bool,
             "OFFLINE_CLEANUP_BOOLEAN_REQUIRED")
    wire._digest(evidence["evidence_sha256"])
    started, ended = evidence["started_ns"], evidence["ended_ns"]
    _require(all(value is None or type(value) is int and value > 0 for value in (started, ended)),
             "OFFLINE_TIMING_INTEGER_REQUIRED")
    exact = (started is not None and ended is not None and evidence["exit_observed"] and evidence["cleanup_verified"]
             and row["created_ns"] <= started <= ended <= row["created_ns"] + row["grant_ns"])
    return (ended - started if exact else row["grant_ns"]), exact


def _validate(document, preparation, directory):
    _require(type(document) is dict and set(document) == {
        "schema", "scope", "scope_id", "directory", "binding", "revision", "status", "rows"},
        "EXACT_OFFLINE_LEDGER_REQUIRED")
    _require(document["schema"] == SCHEMA and document["scope"] == SCOPE
             and type(document["scope_id"]) is str and bool(document["scope_id"])
             and document["directory"] == str(directory)
             and wire._canonical(document["binding"]) == wire._canonical(_binding(preparation)),
             "OFFLINE_LEDGER_BINDING_MISMATCH")
    _require(type(document["revision"]) is int and document["revision"] > 0
             and document["status"] in ("OPEN", "STOPPED") and type(document["rows"]) is list,
             "OFFLINE_LEDGER_STATE_INVALID")
    selected = document["binding"]["selected_origins"]
    seen, charged, reserved, must_stop = set(), 0, 0, False
    for index, row in enumerate(document["rows"]):
        _require(type(row) is dict and set(row) == {
            "attempt_index", "origin_index", "attempt_sha256", "created_ns", "grant_ns",
            "status", "charged_ns", "settlement"}, "EXACT_OFFLINE_ATTEMPT_REQUIRED")
        _require(type(row["attempt_index"]) is int and row["attempt_index"] == index
                 and type(row["origin_index"]) is int and row["origin_index"] in selected
                 and row["origin_index"] not in seen, "OFFLINE_FIRST_ATTEMPT_IDENTITY_INVALID")
        seen.add(row["origin_index"])
        _require(type(row["created_ns"]) is int and row["created_ns"] > 0
                 and type(row["grant_ns"]) is int and row["grant_ns"] > 0
                 and row["grant_ns"] == min(preparation.per_attempt_ns, preparation.cumulative_ns - charged)
                 and type(row["charged_ns"]) is int and 0 <= row["charged_ns"] <= row["grant_ns"],
                 "OFFLINE_INTEGER_TIME_INVALID")
        wire._digest(row["attempt_sha256"])
        _require(row["status"] in ("RESERVED", "CONSUMED"), "OFFLINE_ATTEMPT_STATE_INVALID")
        if row["status"] == "RESERVED":
            reserved += 1
            _require(index == len(document["rows"]) - 1 and row["charged_ns"] == 0
                     and row["settlement"] is None, "OFFLINE_RESERVATION_INVALID")
            charged += row["grant_ns"]
        else:
            expected, exact = _settlement_charge(row, row["settlement"])
            _require(row["charged_ns"] == expected, "OFFLINE_SETTLEMENT_CHARGE_MISMATCH")
            must_stop |= not exact or row["settlement"]["outcome"] != "completed"
            charged += row["charged_ns"]
    _require(len(seen) <= preparation.execution.plan.limits.attempts and reserved <= 1
             and charged <= preparation.cumulative_ns, "OFFLINE_BUDGET_INVARIANT_FAILED")
    _require(not must_stop or document["status"] == "STOPPED", "OFFLINE_FAILURE_STOP_REQUIRED")
    return document


def _witness(directory):
    value = wire._json(_read(directory / "witness.json"))
    _require(type(value) is dict and set(value) == {"phase", "sha256", "previous_sha256", "document"}
             and value["phase"] in ("PENDING", "COMMITTED")
             and wire._sha(wire._canonical(value["document"])) == value["sha256"],
             "OFFLINE_WITNESS_INVALID")
    return value


def _load(directory, preparation):
    witness = _witness(directory)
    _require(witness["phase"] == "COMMITTED", "OFFLINE_LEDGER_INTERRUPTED")
    raw = _read(directory / "ledger.json")
    _require(wire._sha(raw) == witness["sha256"], "OFFLINE_LEDGER_STALE_OR_TAMPERED")
    return _validate(wire._json(raw), preparation, directory)


def _save(directory, document, previous_sha256):
    document["revision"] += 1
    raw = wire._canonical(document)
    witness = dict(phase="PENDING", sha256=wire._sha(raw), previous_sha256=previous_sha256, document=document)
    _atomic_write(directory / "witness.json", wire._canonical(witness))
    _atomic_write(directory / "ledger.json", raw)
    witness["phase"] = "COMMITTED"
    _atomic_write(directory / "witness.json", wire._canonical(witness))
    return copy.deepcopy(document)


def create_offline_ledger(directory, preparation, *, scope_id):
    """Create exclusively. This scope contains engineering simulation records only."""
    binding = _binding(preparation)
    _require(type(scope_id) is str and bool(scope_id.strip()), "EXPLICIT_OFFLINE_SCOPE_ID_REQUIRED")
    directory = Path(directory)
    _directory(directory.parent)
    _require(directory.is_absolute() and ".." not in directory.parts, "ABSOLUTE_LEDGER_DIRECTORY_REQUIRED")
    directory.mkdir(exist_ok=False)
    with (directory / "transaction.lock").open("xb") as stream:
        stream.write(b"0")
    with _transaction(directory):
        document = dict(schema=SCHEMA, scope=SCOPE, scope_id=scope_id, directory=str(directory),
                        binding=binding, revision=0, status="OPEN", rows=[])
        return _save(directory, document, None)


def read_offline_ledger(directory, preparation):
    with _transaction(directory) as directory:
        return _load(directory, preparation)


def reserve_offline_attempt(directory, preparation, origin_index, *, now_ns, settlement_margin_ns):
    """Reserve one first-round simulation using a freshly read accounting state."""
    with _transaction(directory) as directory:
        document = _load(directory, preparation)
        _require(document["status"] == "OPEN", "OFFLINE_LEDGER_STOPPED")
        _require(all(row["status"] == "CONSUMED" for row in document["rows"]), "OFFLINE_ATTEMPT_ALREADY_RESERVED")
        _require(all(row["origin_index"] != origin_index for row in document["rows"]), "OFFLINE_ORIGIN_ALREADY_ATTEMPTED")
        accounting = supervision.AttemptAccounting(len(document["rows"]), sum(row["charged_ns"] for row in document["rows"]))
        attempt = supervision.prepare_supervised_attempt(preparation, origin_index, accounting,
                                                        now_ns=now_ns, settlement_margin_ns=settlement_margin_ns)
        previous = wire._sha(wire._canonical(document))
        document["rows"].append(dict(attempt_index=accounting.attempt_index, origin_index=origin_index,
                                     attempt_sha256=attempt.attempt_sha256, created_ns=now_ns,
                                     grant_ns=attempt.outer_deadline_ns - now_ns, status="RESERVED",
                                     charged_ns=0, settlement=None))
        _validate(document, preparation, directory)
        _save(directory, document, previous)
        return attempt


def settle_offline_attempt(directory, preparation, attempt_sha256, *, outcome, started_ns, ended_ns,
                           exit_observed, cleanup_verified, evidence_sha256):
    """Adopt caller-labelled synthetic evidence, conservatively charging uncertainty."""
    _require(outcome in ("completed", "numeric_failure", "orchestration_abort", "cleanup", "protection", "source_or_input"),
             "OFFLINE_OUTCOME_REQUIRED")
    _require(type(exit_observed) is bool and type(cleanup_verified) is bool, "OFFLINE_CLEANUP_BOOLEAN_REQUIRED")
    wire._digest(evidence_sha256)
    wire._digest(attempt_sha256)
    _require(all(value is None or type(value) is int and value > 0 for value in (started_ns, ended_ns)),
             "OFFLINE_TIMING_INTEGER_REQUIRED")
    evidence = dict(outcome=outcome, started_ns=started_ns, ended_ns=ended_ns, exit_observed=exit_observed,
                    cleanup_verified=cleanup_verified, evidence_sha256=evidence_sha256)
    with _transaction(directory) as directory:
        document = _load(directory, preparation)
        row = next((row for row in document["rows"] if row["attempt_sha256"] == attempt_sha256), None)
        _require(row is not None, "OFFLINE_RESERVATION_NOT_FOUND")
        if row["status"] == "CONSUMED":
            _require(row["settlement"] == evidence, "OFFLINE_CONFLICTING_SETTLEMENT")
            return document
        previous = wire._sha(wire._canonical(document))
        row["charged_ns"], exact = _settlement_charge(row, evidence)
        row["status"], row["settlement"] = "CONSUMED", evidence
        if not exact or outcome != "completed":
            document["status"] = "STOPPED"
        _validate(document, preparation, directory)
        return _save(directory, document, previous)


def recover_offline_ledger(directory, preparation):
    """Retain interrupted evidence, consume orphan reservations at full grant, stop."""
    with _transaction(directory) as directory:
        witness = _witness(directory)
        document = _validate(copy.deepcopy(witness["document"]), preparation, directory)
        ledger = directory / "ledger.json"
        raw = _read(ledger) if os.path.lexists(ledger) else None
        digest = wire._sha(raw) if raw is not None else None
        if witness["phase"] == "COMMITTED":
            document = _load(directory, preparation)
            _require(any(row["status"] == "RESERVED" for row in document["rows"]), "OFFLINE_RECOVERY_NOT_REQUIRED")
        else:
            _require(digest in (witness["previous_sha256"], witness["sha256"]), "OFFLINE_PENDING_LEDGER_CONFLICT")
        archive = directory / ("interruption_" + uuid.uuid4().hex)
        archive.mkdir(exist_ok=False)
        for name in ("witness.json", "ledger.json"):
            path = directory / name
            if os.path.lexists(path):
                with (archive / name).open("xb") as stream:
                    stream.write(_read(path))
                    stream.flush()
                    os.fsync(stream.fileno())
        for row in document["rows"]:
            if row["status"] == "RESERVED":
                row.update(status="CONSUMED", charged_ns=row["grant_ns"], settlement=dict(outcome="interrupted",
                           started_ns=None, ended_ns=None, exit_observed=False, cleanup_verified=False,
                           evidence_sha256=wire._sha(_read(archive / "witness.json"))))
        document["status"] = "STOPPED"
        _validate(document, preparation, directory)
        return _save(directory, document, digest)


def execute_accounted_provincial_attempt(_attempt, **_arguments):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")
