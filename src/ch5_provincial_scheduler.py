"""Offline global slots, cumulative reservations and explicit bounded retry routing."""


def main(_argv=None):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")


if __name__ == "__main__":
    main()

import copy
import os
from pathlib import Path
import uuid

import ch5_provincial_accounting as accounting

wire = accounting.wire
supervision = accounting.supervision
_require = wire._require
SCOPE = "PROVINCIAL_OFFLINE_GLOBAL_SCHEDULING"
SCHEMA = "CH5_PROVINCIAL_OFFLINE_SCHEDULER_V1"
ACCOUNTING_SHA = "08030e80ebd376255a7a0195a482f8ad5ac269c85558e2abaec2923b39828e68"


def _binding(preparation):
    _require(wire._sha(Path(accounting.__file__).read_bytes()) == ACCOUNTING_SHA,
             "ACCEPTED_ACCOUNTING_SOURCE_CHANGED")
    result = accounting._binding(preparation)
    limits = preparation.execution.plan.limits
    result.update(scheduler_source_sha256=wire._sha(Path(__file__).read_bytes()),
                  scientific_workers=limits.scientific_workers, automatic_retries=limits.automatic_retries)
    return result


def _committed_ns(document):
    return sum(row["grant_ns"] if row["status"] == "RESERVED" else row["charged_ns"] for row in document["rows"])


def _next_origin(document):
    latest = {row["origin_index"]: row for row in document["rows"]}
    for index in document["binding"]["selected_origins"]:
        if index not in latest:
            return index, 0
    for index in document["binding"]["selected_origins"]:
        row = latest[index]
        if row["status"] == "CONSUMED" and row["retryable"]:
            return index, row["retry_index"] + 1
    return None


def _derived_status(document):
    for row in document["rows"]:
        if row["status"] == "CONSUMED":
            _, exact = accounting._settlement_charge(row, row["settlement"])
            if exact and row["settlement"]["outcome"] == "completed":
                continue
            retry = (row["settlement"]["outcome"] == "numeric_failure" and row["retryable"] and exact
                     and row["retry_index"] < document["binding"]["automatic_retries"])
            if not retry:
                return "STOPPED"
    if all(row["status"] == "CONSUMED" for row in document["rows"]) and _next_origin(document) is None:
        return "COMPLETED"
    return "OPEN"


def _validate(document, preparation, directory):
    _require(type(document) is dict and set(document) == {
        "schema", "scope", "scope_id", "directory", "binding", "revision", "status", "stop_reason", "rows"},
        "EXACT_OFFLINE_SCHEDULE_REQUIRED")
    _require(document["schema"] == SCHEMA and document["scope"] == SCOPE
             and type(document["scope_id"]) is str and bool(document["scope_id"].strip())
             and document["directory"] == str(directory)
             and wire._canonical(document["binding"]) == wire._canonical(_binding(preparation)),
             "OFFLINE_SCHEDULE_BINDING_MISMATCH")
    _require(type(document["revision"]) is int and document["revision"] > 0
             and document["status"] in ("OPEN", "COMPLETED", "STOPPED") and type(document["rows"]) is list,
             "OFFLINE_SCHEDULE_STATE_INVALID")
    binding, latest, active = document["binding"], {}, 0
    _require(len(document["rows"]) <= binding["attempts"], "OFFLINE_TOTAL_ATTEMPT_CAP_EXCEEDED")
    for index, row in enumerate(document["rows"]):
        _require(type(row) is dict and set(row) == {
            "attempt_index", "origin_index", "retry_index", "accounted_before_ns", "created_ns", "grant_ns",
            "settlement_margin_ns", "attempt_sha256", "status", "charged_ns", "retryable", "settlement"},
            "EXACT_OFFLINE_SCHEDULE_ROW_REQUIRED")
        fields = ("attempt_index", "origin_index", "retry_index", "accounted_before_ns", "created_ns",
                  "grant_ns", "settlement_margin_ns", "charged_ns")
        _require(all(type(row[key]) is int and row[key] >= 0 for key in fields)
                 and row["attempt_index"] == index and row["origin_index"] in binding["selected_origins"]
                 and row["created_ns"] > 0 and row["grant_ns"] > 0
                 and row["grant_ns"] == min(binding["per_attempt_ns"], binding["cumulative_ns"] - row["accounted_before_ns"])
                 and 0 < row["settlement_margin_ns"] < row["grant_ns"]
                 and row["charged_ns"] <= row["grant_ns"] and type(row["retryable"]) is bool,
                 "OFFLINE_SCHEDULE_INTEGER_OR_LIMIT_INVALID")
        previous = latest.get(row["origin_index"])
        _require(row["retry_index"] == (0 if previous is None else previous["retry_index"] + 1)
                 and row["retry_index"] <= binding["automatic_retries"]
                 and (previous is None or previous["status"] == "CONSUMED" and previous["retryable"]),
                 "OFFLINE_RETRY_LINEAGE_INVALID")
        latest[row["origin_index"]] = row
        summary = dict(scope=supervision.SCOPE, preparation_sha256=preparation.preparation_sha256,
                       origin_index=row["origin_index"], attempt_index=index, charged_ns=row["accounted_before_ns"],
                       retry_index=row["retry_index"], created_ns=row["created_ns"],
                       outer_deadline_ns=row["created_ns"] + row["grant_ns"],
                       worker_deadline_ns=row["created_ns"] + row["grant_ns"] - row["settlement_margin_ns"])
        _require(wire._sha(wire._canonical(summary)) == row["attempt_sha256"], "OFFLINE_ATTEMPT_DIGEST_MISMATCH")
        _require(row["status"] in ("RESERVED", "CONSUMED"), "OFFLINE_SCHEDULE_ROW_STATE_INVALID")
        if row["status"] == "RESERVED":
            active += 1
            _require(row["charged_ns"] == 0 and row["settlement"] is None and row["retryable"] is False,
                     "OFFLINE_ACTIVE_ROW_INVALID")
        else:
            charge, exact = accounting._settlement_charge(row, row["settlement"])
            _require(row["charged_ns"] == charge and (not row["retryable"] or
                     row["settlement"]["outcome"] == "numeric_failure" and exact), "OFFLINE_RETRY_OR_CHARGE_INVALID")
    _require(active <= binding["scientific_workers"] and _committed_ns(document) <= binding["cumulative_ns"],
             "OFFLINE_GLOBAL_CAP_INVARIANT_FAILED")
    derived = _derived_status(document)
    if document["status"] == "STOPPED":
        _require(document["stop_reason"] in ("FAILURE", "ATTEMPT_CAP_EXHAUSTED", "CUMULATIVE_CAP_EXHAUSTED", "INTERRUPTED"),
                 "OFFLINE_STOP_REASON_REQUIRED")
    else:
        _require(document["stop_reason"] is None and document["status"] == derived, "OFFLINE_STATUS_INVARIANT_FAILED")
    return document


def _load(directory, preparation):
    witness = accounting._witness(directory)
    _require(witness["phase"] == "COMMITTED", "OFFLINE_LEDGER_INTERRUPTED")
    raw = accounting._read(directory / "ledger.json")
    _require(wire._sha(raw) == witness["sha256"], "OFFLINE_LEDGER_STALE_OR_TAMPERED")
    return _validate(wire._json(raw), preparation, directory)


def _save(directory, document, preparation, previous):
    # Validate the next positive revision before invoking the accepted writer.
    check = dict(document, revision=document["revision"] + 1)
    _validate(check, preparation, directory)
    return accounting._save(directory, document, previous)


def create_offline_schedule(directory, preparation, *, scope_id):
    binding = _binding(preparation)
    _require(type(scope_id) is str and bool(scope_id.strip()), "EXPLICIT_OFFLINE_SCOPE_ID_REQUIRED")
    directory = Path(directory)
    accounting._directory(directory.parent)
    _require(directory.is_absolute() and ".." not in directory.parts, "ABSOLUTE_LEDGER_DIRECTORY_REQUIRED")
    directory.mkdir(exist_ok=False)
    with (directory / "transaction.lock").open("xb") as stream:
        stream.write(b"0")
    with accounting._transaction(directory):
        document = dict(schema=SCHEMA, scope=SCOPE, scope_id=scope_id, directory=str(directory), binding=binding,
                        revision=0, status="OPEN", stop_reason=None, rows=[])
        return _save(directory, document, preparation, None)


def read_offline_schedule(directory, preparation):
    with accounting._transaction(directory) as directory:
        return _load(directory, preparation)


def reserve_next_offline_attempt(directory, preparation, *, now_ns, settlement_margin_ns):
    """Poll one deterministic slot. Active grants are held against the global cap."""
    _require(type(now_ns) is int and now_ns > 0 and type(settlement_margin_ns) is int and settlement_margin_ns > 0,
             "EXPLICIT_OFFLINE_CLOCK_AND_MARGIN_REQUIRED")
    with accounting._transaction(directory) as directory:
        document = _load(directory, preparation)
        _require(document["status"] != "STOPPED", "OFFLINE_SCHEDULE_STOPPED")
        if document["status"] == "COMPLETED":
            return None
        active = sum(row["status"] == "RESERVED" for row in document["rows"])
        candidate = _next_origin(document)
        if active >= document["binding"]["scientific_workers"] or candidate is None:
            return None
        committed = _committed_ns(document)
        reason = None
        if len(document["rows"]) >= document["binding"]["attempts"]:
            reason = "ATTEMPT_CAP_EXHAUSTED"
        elif min(preparation.per_attempt_ns, preparation.cumulative_ns - committed) <= settlement_margin_ns:
            reason = "CUMULATIVE_CAP_EXHAUSTED"
        if reason is not None:
            if not active:
                previous = wire._sha(wire._canonical(document))
                document.update(status="STOPPED", stop_reason=reason)
                _save(directory, document, preparation, previous)
            return None
        origin_index, retry_index = candidate
        state = supervision.AttemptAccounting(len(document["rows"]), committed, retry_index)
        attempt = supervision.prepare_supervised_attempt(preparation, origin_index, state,
                                                        now_ns=now_ns, settlement_margin_ns=settlement_margin_ns)
        previous = wire._sha(wire._canonical(document))
        document["rows"].append(dict(attempt_index=state.attempt_index, origin_index=origin_index,
            retry_index=retry_index, accounted_before_ns=committed, created_ns=now_ns,
            grant_ns=attempt.outer_deadline_ns - now_ns, settlement_margin_ns=settlement_margin_ns,
            attempt_sha256=attempt.attempt_sha256, status="RESERVED", charged_ns=0, retryable=False, settlement=None))
        _save(directory, document, preparation, previous)
        return attempt


def settle_offline_scheduled_attempt(directory, preparation, attempt_sha256, *, retryable=False, **evidence):
    """Route only explicitly retryable, precisely timed synthetic numeric failures."""
    _require(type(retryable) is bool, "EXPLICIT_OFFLINE_RETRY_BOOLEAN_REQUIRED")
    wire._digest(attempt_sha256)
    _require(type(evidence) is dict and evidence.get("outcome") != "interrupted", "OFFLINE_OUTCOME_REQUIRED")
    with accounting._transaction(directory) as directory:
        document = _load(directory, preparation)
        row = next((row for row in document["rows"] if row["attempt_sha256"] == attempt_sha256), None)
        _require(row is not None, "OFFLINE_RESERVATION_NOT_FOUND")
        charge, exact = accounting._settlement_charge(row, evidence)
        _require(not retryable or evidence["outcome"] == "numeric_failure" and exact, "OFFLINE_RETRY_EVIDENCE_INVALID")
        if row["status"] == "CONSUMED":
            _require(row["settlement"] == evidence and row["retryable"] == retryable, "OFFLINE_CONFLICTING_SETTLEMENT")
            return document
        previous = wire._sha(wire._canonical(document))
        row.update(status="CONSUMED", charged_ns=charge, retryable=retryable, settlement=evidence)
        if document["status"] != "STOPPED":
            document["status"] = _derived_status(document)
            document["stop_reason"] = "FAILURE" if document["status"] == "STOPPED" else None
        return _save(directory, document, preparation, previous)


def recover_offline_schedule(directory, preparation):
    """Archive interruption evidence, consume every outstanding grant, then stop."""
    with accounting._transaction(directory) as directory:
        witness = accounting._witness(directory)
        document = _validate(copy.deepcopy(witness["document"]), preparation, directory)
        path = directory / "ledger.json"
        raw = accounting._read(path) if os.path.lexists(path) else None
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
                    stream.write(accounting._read(path))
                    stream.flush()
                    os.fsync(stream.fileno())
        for row in document["rows"]:
            if row["status"] == "RESERVED":
                row.update(status="CONSUMED", charged_ns=row["grant_ns"], retryable=False,
                    settlement=dict(outcome="interrupted", started_ns=None, ended_ns=None, exit_observed=False,
                                    cleanup_verified=False, evidence_sha256=wire._sha(accounting._read(archive / "witness.json"))))
        document.update(status="STOPPED", stop_reason="INTERRUPTED")
        return _save(directory, document, preparation, digest)


def execute_scheduled_provincial_attempt(_attempt, **_arguments):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")
