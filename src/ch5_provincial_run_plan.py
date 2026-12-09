"""Finite contract drafts and original first-round provincial task preparation."""


def main(_argv=None):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")


if __name__ == "__main__":
    main()

from dataclasses import asdict, dataclass, field
from math import isfinite
from pathlib import Path

from ch5_two_asset_hank.multi_province import outer_provincial_worker_startup as startup

wire = startup.wire
SCHEMA = "CH5_PROVINCIAL_FINITE_RUN_CONTRACT_DRAFT_V1"
SCOPE = "INITIAL_PROVINCIAL_TASK_PREPARATION_NOT_RUN_AUTHORITY"
PIN_FIELDS = ("startup_sha256", "transport_sha256", "source_manifest_sha256", "plan_source_sha256")
LIMIT_FIELDS = ("selected_origins", "attempts", "per_attempt_seconds", "cumulative_seconds",
                "process_memory_bytes", "scientific_workers", "automatic_retries")
FALSE_FLAGS = startup.FALSE_FLAGS


@dataclass(frozen=True)
class FiniteRunLimits:
    selected_origins: tuple
    attempts: int
    per_attempt_seconds: int | float
    cumulative_seconds: int | float
    process_memory_bytes: int
    scientific_workers: int
    automatic_retries: int


def _limits(values):
    wire._require(type(values) is dict and set(values) == set(LIMIT_FIELDS),
                  "EXACT_SEVEN_RUN_LIMIT_FIELDS_REQUIRED")
    origins = values["selected_origins"]
    wire._require(type(origins) is list and 0 < len(origins) <= 31
                  and all(type(index) is int and 0 <= index < 31 for index in origins)
                  and len(set(origins)) == len(origins), "UNIQUE_SELECTED_PROVINCIAL_INDICES_REQUIRED")
    for name in ("attempts", "process_memory_bytes", "scientific_workers"):
        wire._require(type(values[name]) is int and values[name] > 0,
                      "POSITIVE_INTEGER_RUN_LIMIT_REQUIRED " + name)
    wire._require(type(values["automatic_retries"]) is int and values["automatic_retries"] >= 0,
                  "NONNEGATIVE_RETRY_LIMIT_REQUIRED")
    for name in ("per_attempt_seconds", "cumulative_seconds"):
        value = values[name]
        # JSON integers are finite, including integers too large for float().
        wire._require(type(value) in (int, float) and value > 0
                      and (type(value) is int or isfinite(value)), "POSITIVE_FINITE_TIME_REQUIRED " + name)
    wire._require(values["attempts"] >= len(origins), "FIRST_PASS_EXCEEDS_ATTEMPT_CAP")
    return FiniteRunLimits(**dict(values, selected_origins=tuple(origins)))


def _check_plan_source(expected_sha256):
    wire._require(wire._sha(Path(__file__).read_bytes()) == wire._digest(expected_sha256),
                  "PLAN_EXTENSION_SOURCE_MISMATCH")


def encode_provincial_run_contract(limits, *, startup_sha256, transport_sha256,
                                   source_manifest_sha256, plan_source_sha256):
    """Encode explicit draft values. Actual Owner authority is recorded separately.

    Attempts cap the total across origins and retries. Every selected origin has
    one first-pass task, in the supplied order. Time, memory, worker and retry
    fields are caps for a future supervisor, with no enforcement in this module.
    """
    checked = _limits(limits)
    pins = dict(startup_sha256=startup_sha256, transport_sha256=transport_sha256,
                source_manifest_sha256=source_manifest_sha256, plan_source_sha256=plan_source_sha256)
    for value in pins.values():
        wire._digest(value)
    _check_plan_source(plan_source_sha256)
    document = dict(schema=SCHEMA, scope=SCOPE, limits=asdict(checked), **pins,
                    **dict.fromkeys(FALSE_FLAGS, False))
    return wire._bytes(wire._canonical(document))


@dataclass(frozen=True, init=False)
class PreparedProvincialRunPlan:
    worker_inputs: startup.PreparedProvincialWorkerInputs
    requests: tuple
    selected_requests: tuple
    limits: FiniteRunLimits
    contract_raw: bytes
    contract_sha256: str
    plan_sha256: str
    scope: str = field(default=SCOPE, init=False)
    runtime_admitted: bool = field(default=False, init=False)
    consumer_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    independent_scientific_acceptance: bool = field(default=False, init=False)
    Results: bool = field(default=False, init=False)
    REAL_GE: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)

    def __init__(self, *_args, **_kwargs):
        raise ValueError("PROVINCIAL_RUN_PLAN_FACTORY_REQUIRED")


def prepare_provincial_run_plan(
    contract_raw, startup_raw, transport_raw, *, expected_contract_sha256,
    expected_startup_sha256, expected_transport_sha256, expected_source_manifest_sha256,
    expected_worker_source_sha256, expected_plan_source_sha256, expected_context, source_root,
):
    """Check the draft at one boundary, then reuse the original request tuple.

    Startup reconstructs the batch once. Ordinary selected-origin iteration
    uses those objects directly. A future process/launch boundary must perform
    its own checks under an applicable finite decision and external identity.
    """
    wire._bytes(contract_raw)
    wire._require(wire._sha(contract_raw) == wire._digest(expected_contract_sha256),
                  "RUN_CONTRACT_DIGEST_MISMATCH")
    document = wire._json(contract_raw)
    wire._require(type(document) is dict
                  and set(document) == {"schema", "scope", "limits", *PIN_FIELDS, *FALSE_FLAGS}
                  and document["schema"] == SCHEMA and document["scope"] == SCOPE,
                  "EXACT_PROVINCIAL_RUN_DRAFT_REQUIRED")
    wire._require(all(document[flag] is False for flag in FALSE_FLAGS), "UNADMITTED_RUN_DRAFT_REQUIRED")
    wire._require(wire._canonical(document) == contract_raw, "CANONICAL_RUN_DRAFT_REQUIRED")
    pins = (expected_startup_sha256, expected_transport_sha256,
            expected_source_manifest_sha256, expected_plan_source_sha256)
    for name, expected in zip(PIN_FIELDS, pins):
        wire._require(wire._digest(document[name]) == wire._digest(expected),
                      "RUN_DRAFT_PIN_MISMATCH " + name)
    _check_plan_source(expected_plan_source_sha256)
    limits = _limits(document["limits"])
    prepared = startup.rehydrate_provincial_worker_startup(
        startup_raw, transport_raw, expected_startup_sha256=expected_startup_sha256,
        expected_transport_sha256=expected_transport_sha256,
        expected_source_manifest_sha256=expected_source_manifest_sha256,
        expected_worker_source_sha256=expected_worker_source_sha256,
        expected_context=expected_context, source_root=source_root,
    )
    selected = tuple(prepared.requests[index] for index in limits.selected_origins)
    plan = object.__new__(PreparedProvincialRunPlan)
    summary = dict(scope=SCOPE, contract_sha256=expected_contract_sha256)
    values = dict(worker_inputs=prepared, requests=prepared.requests, selected_requests=selected,
                  limits=limits, contract_raw=contract_raw, contract_sha256=expected_contract_sha256,
                  plan_sha256=wire._sha(wire._canonical(summary)), scope=SCOPE,
                  **dict.fromkeys(FALSE_FLAGS, False))
    for name, value in values.items():
        object.__setattr__(plan, name, value)
    return plan


def execute_provincial_run_plan(_plan):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")
