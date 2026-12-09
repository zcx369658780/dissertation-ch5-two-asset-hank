"""Original first-round wage bindings and data guards for provincial tasks."""


def main(_argv=None):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")


if __name__ == "__main__":
    main()

from dataclasses import dataclass, field
from pathlib import Path
from types import CodeType, FunctionType

import ch5_provincial_run_plan as run_plan
from ch5_two_asset_hank.multi_province import outer_ha_blackbox_executor as executor
from ch5_two_asset_hank.multi_province.outer_runtime_guards import ExternalStateGuard

SCOPE = "SUPPLIED_INITIAL_PROVINCIAL_EXECUTION_PREPARATION"
BACKEND_METHODS = ("__init__", "prepare", "check_identity", "initializer", "hjb", "kfe",
                   "aggregate", "at_tax", "reply")


@dataclass(frozen=True)
class InitialWageExecutionBinding:
    context: object
    record: object
    entering_snapshot: bytes
    consumer_manifest: bytes
    origin_index: int
    binding_sha256: str
    scope: str = field(default=SCOPE, init=False)
    permission_granted: bool = field(default=False, init=False)
    consumer_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)


@dataclass(frozen=True)
class PreparedInitialOriginExecution:
    binding: InitialWageExecutionBinding
    request: object
    grid: object
    params: object
    numerics: object
    execution_sha256: str
    scope: str = field(default=SCOPE, init=False)
    runtime_admitted: bool = field(default=False, init=False)


@dataclass(frozen=True)
class PreparedInitialProvincialExecution:
    plan: run_plan.PreparedProvincialRunPlan
    origins: tuple
    kernel_code_pins: tuple
    execution_sha256: str
    scope: str = field(default=SCOPE, init=False)
    runtime_admitted: bool = field(default=False, init=False)
    consumer_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    independent_scientific_acceptance: bool = field(default=False, init=False)
    Results: bool = field(default=False, init=False)
    REAL_GE: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)


def _kernel_code_pins(verified):
    """Compare loaded driver/backend definitions with the declared source bytes."""
    wire = run_plan.wire
    path = Path(executor.__file__).resolve()
    wire._require(verified.root in path.parents, "EXECUTOR_SOURCE_ROOT_MISMATCH")
    relative = path.relative_to(verified.root).as_posix()
    wire._require(relative in verified.files and path.read_bytes() == verified.files[relative],
                  "EXECUTOR_SOURCE_PIN_MISMATCH")
    compiled = compile(verified.files[relative], str(path), "exec", dont_inherit=True, optimize=0)
    targets = [(executor, "_drive_origin_phases", ("_drive_origin_phases",))]
    targets += [(executor._OriginalHABackend, name, ("_OriginalHABackend", name)) for name in BACKEND_METHODS]
    pins = []
    for owner, name, names in targets:
        function = vars(owner).get(name)
        wire._require(type(function) is FunctionType and function.__globals__ is vars(executor)
                      and function.__module__ == executor.__name__
                      and Path(function.__code__.co_filename).resolve() == path,
                      "EXECUTOR_FUNCTION_BINDING_MISMATCH")
        expected = compiled
        for part in names:
            expected = next((code for code in expected.co_consts
                             if type(code) is CodeType and code.co_name == part), None)
            wire._require(expected is not None, "EXECUTOR_COMPILED_FUNCTION_MISSING")
        code_sha = run_plan.startup._code_sha(function.__code__)
        wire._require(code_sha == run_plan.startup._code_sha(expected), "EXECUTOR_FUNCTION_CODE_MISMATCH")
        pins.append((relative, ".".join(names), code_sha, function.__code__.co_filename))
    return tuple(pins)


def prepare_initial_provincial_execution(
    contract_raw, startup_raw, transport_raw, *, expected_execution_source_sha256, **plan_arguments,
):
    """Prepare bindings in one receiving pass, using the original selected requests.

    The binding exposes context/record/snapshot/manifest fields consumed by the
    frozen backend. Original backend construction and scientific execution are
    handled by a future admitted worker.
    """
    wire = run_plan.wire
    wire._require(wire._sha(Path(__file__).read_bytes()) == wire._digest(expected_execution_source_sha256),
                  "INITIAL_EXECUTION_EXTENSION_SOURCE_MISMATCH")
    plan = run_plan.prepare_provincial_run_plan(contract_raw, startup_raw, transport_raw, **plan_arguments)
    prepared = plan.worker_inputs
    bundle = prepared.bundle
    bridge = run_plan.startup.bridge
    record = bundle.household_batch.wage_record
    wire._require(bundle.household_batch.context.entering_iteration == 1
                  and type(record) is bridge.Temp31EffectiveWageRecord
                  and record.semantics == bridge.SUPPLIED_INITIAL_NET_WAGE_GUESS,
                  "SUPPLIED_INITIAL_EXECUTION_RECORD_REQUIRED")
    pins = _kernel_code_pins(prepared.verified_source)
    origins = []
    for request in plan.selected_requests:
        summary = dict(scope=SCOPE, plan_sha256=plan.plan_sha256, origin_index=request.origin_index,
                       execution_source_sha256=expected_execution_source_sha256)
        binding_sha = wire._sha(wire._canonical(summary))
        binding = InitialWageExecutionBinding(
            request.context, record, bundle.candidate_batch.entering_snapshot,
            prepared.verified_source.declaration, request.origin_index, binding_sha,
        )
        origins.append(PreparedInitialOriginExecution(
            binding, request, bundle.grid, bundle.params, bundle.numerics, binding_sha,
        ))
    identity = wire._canonical(dict(scope=SCOPE, plan_sha256=plan.plan_sha256,
                                   execution_source_sha256=expected_execution_source_sha256,
                                   kernel_code_pins=pins, origins=[origin.execution_sha256 for origin in origins]))
    return PreparedInitialProvincialExecution(plan, tuple(origins), pins, wire._sha(identity))


def capture_initial_origin_guard(origin, *, modules, np):
    """Capture existing data/object guards at a phase-sequence boundary."""
    wire = run_plan.wire
    wire._require(type(origin) is PreparedInitialOriginExecution and origin.scope == SCOPE
                  and origin.runtime_admitted is False, "UNADMITTED_INITIAL_ORIGIN_REQUIRED")
    binding, request = origin.binding, origin.request
    wire._require(type(binding) is InitialWageExecutionBinding and binding.scope == SCOPE
                  and all(getattr(binding, name) is False for name in
                          ("permission_granted", "consumer_ready", "scientific_acceptance", "model_activation"))
                  and request.context is binding.context and request.inputs.wage_record is binding.record
                  and type(binding.origin_index) is int and type(request.origin_index) is int
                  and type(request.inputs.origin_index) is int and binding.origin_index == request.origin_index
                  and request.inputs.origin_index == request.origin_index,
                  "INITIAL_ORIGIN_BINDING_CHANGED")
    return ExternalStateGuard.capture(request=request, grid=origin.grid, params=origin.params,
                                      numerics=origin.numerics, modules=modules, np=np, binding=binding)


def execute_initial_provincial_origin(_origin, **_arguments):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")
