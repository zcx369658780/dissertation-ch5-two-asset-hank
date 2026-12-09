"""Verify original phase definitions at the prepared provincial worker boundary."""
from dataclasses import fields, is_dataclass
import importlib
from importlib.machinery import ExtensionFileLoader
from pathlib import Path
import sys
from types import BuiltinFunctionType, CodeType, FunctionType

import ch5_provincial_initial_execution as initial
from ch5_provincial_kernel_loader import loaded_scientific_sources
from ch5_two_asset_hank.multi_province.outer_runtime_guards import _regular_path

MULTI = "ch5_two_asset_hank.multi_province."
ROLE_MODULES = {
    "initializer": MULTI + "temp31_asset_return_initializer",
    "hjb": "ch5_two_asset_hank.temp31_netwage_hjb",
    "kfe": "ch5_two_asset_hank.matlab_faithful_kfe",
    "aggregation": "exports.matlab_faithful_two_asset_ha",
    "adapter": MULTI + "outer_ha_batch_adapter",
}
PROJECT_TARGETS = {
    "initializer": ("temp31_asset_return_initial_arrays", "_v010_labor_guess"),
    "hjb": ("solve_temp31_netwage_hjb",),
    "kfe": ("solve_matlab_faithful_stationary_kfe",),
    "aggregation": ("aggregate_stationary_household", "matlab_faithful_illiquid_return"),
    "snapshot": ("capture_consumption_snapshot", "encode_consumption_snapshot"),
    "progress": ("PhaseProgressLog.attempt", "PhaseProgressLog.returned", "PhaseProgressLog.hjb_state",
                 "PhaseProgressLog._emit", "PhaseProgressLog._check_deadline", "PhaseProgressLog.completed",
                 "PhaseProgressLog.stopped", "bounded_report"),
    "failure_state": ("encode_hjb_state",),
}
REPLY_FIELDS = ("request", "initializer_inputs", "hjb_inputs", "post_grid_sha256", "ct", "household_lt",
                "at", "bt", "at_tax", "converged", "units", "consumption_snapshot")


def _source_relative(name):
    path = name.replace(".", "/") + ".py"
    return path if name.startswith("exports.") else "src/" + path


def _pin_functions(module, path, raw, targets):
    wire = initial.run_plan.wire
    code_sha = initial.run_plan.startup._code_sha
    original = compile(raw, str(path), "exec", dont_inherit=True, optimize=0)
    rows = []
    for target in targets:
        parts = target.split(".")
        expected, live = original, module
        for name in parts:
            expected = next((item for item in expected.co_consts
                             if type(item) is CodeType and item.co_name == name), None)
            wire._require(expected is not None, "ORIGINAL_PHASE_DEFINITION_MISSING " + target)
            live = vars(live).get(name)
            wire._require(live is not None, "LOADED_PHASE_DEFINITION_MISSING " + target)
        wire._require(type(live) is FunctionType and live.__globals__ is vars(module)
                      and live.__module__ == module.__name__
                      and live.__code__.co_filename == str(path),
                      "PHASE_DEFINITION_OWNER_MISMATCH " + target)
        digest = code_sha(live.__code__)
        wire._require(code_sha(expected) == digest, "PHASE_DEFINITION_CODE_MISMATCH " + target)
        rows.append(dict(module=module.__name__, definition=target, path=str(path),
                         source_sha256=wire._sha(raw), code_sha256=digest))
    return rows


def _external_targets(modules, environment_files):
    wire = initial.run_plan.wire
    brentq_module = importlib.import_module("scipy.optimize._zeros_py")
    solve_module = importlib.import_module("scipy.sparse.linalg._dsolve.linsolve")
    optimize = importlib.import_module("scipy.optimize")
    sparse_linalg = importlib.import_module("scipy.sparse.linalg")
    wire._require(optimize.brentq is brentq_module.brentq and modules["initializer"].brentq is brentq_module.brentq,
                  "INITIALIZER_BRENTQ_BINDING_MISMATCH")
    wire._require(modules["hjb"].linalg is sparse_linalg and modules["kfe"].linalg is sparse_linalg
                  and sparse_linalg.spsolve is solve_module.spsolve, "HJB_KFE_SPSOLVE_BINDING_MISMATCH")
    declared = {row["path"]: row for row in environment_files}

    def source(module):
        path = Path(module.__file__)
        wire._require(str(path) in declared, "NUMERICAL_DEPENDENCY_NOT_IN_CONTRACT")
        _regular_path(path)
        raw = path.read_bytes()
        pin = declared[str(path)]
        wire._require(len(raw) == pin["byte_count"] and wire._sha(raw) == pin["sha256"],
                      "NUMERICAL_DEPENDENCY_SOURCE_MISMATCH")
        return path, raw

    python_rows = []
    for module, name in ((brentq_module, "brentq"), (solve_module, "spsolve")):
        path, raw = source(module)
        python_rows.extend(_pin_functions(module, path, raw, (name,)))
    native_rows = []
    for owner, key, name, entries in (
        (brentq_module, "_zeros", "scipy.optimize._zeros", ("_brentq",)),
        (solve_module, "_superlu", "scipy.sparse.linalg._dsolve._superlu", ("gssv", "gstrf")),
    ):
        extension = importlib.import_module(name)
        wire._require(vars(owner).get(key) is extension and type(extension.__loader__) is ExtensionFileLoader,
                      "NUMERICAL_EXTENSION_LINK_MISMATCH")
        path, raw = source(extension)
        for entry in entries:
            function = vars(extension).get(entry)
            wire._require(type(function) is BuiltinFunctionType and function.__self__ is extension
                          and function.__name__ == entry, "NUMERICAL_EXTENSION_ENTRY_MISMATCH " + entry)
        native_rows.append(dict(module=name, path=str(path), source_sha256=wire._sha(raw), entries=list(entries)))
    return python_rows, native_rows


def verify_prepared_phase_definitions(prepared, finder, *, environment_files):
    """Read back selected live definitions and links without dispatching a phase."""
    wire = initial.run_plan.wire
    wire._require(type(prepared) is initial.PreparedInitialProvincialExecution
                  and all(getattr(prepared, flag) is False for flag in initial.run_plan.FALSE_FLAGS),
                  "UNADMITTED_PHASE_PREPARATION_REQUIRED")
    verified = prepared.plan.worker_inputs.verified_source
    pins = initial._kernel_code_pins(verified)
    wire._require(pins == prepared.kernel_code_pins, "PREPARED_PHASE_DRIVER_CODE_CHANGED")
    wire._require(initial.executor.SOURCE_ROLES == {role: _source_relative(name)
                  for role, name in ROLE_MODULES.items()}, "ORIGINAL_PHASE_ROLE_MAP_CHANGED")
    names = dict(ROLE_MODULES, snapshot=MULTI + "outer_consumption_snapshot",
                 progress=MULTI + "outer_worker_phase_progress", failure_state=MULTI + "outer_b1_return_evidence")
    modules = {role: importlib.import_module(name) for role, name in names.items()}
    bound = {row["module"]: row for row in loaded_scientific_sources(finder)}
    targets = []
    for role, module in modules.items():
        relative = _source_relative(names[role])
        path = verified.root / relative
        raw = verified.files[relative]
        receipt = bound.get(names[role])
        wire._require(sys.modules.get(names[role]) is module and receipt is not None
                      and Path(receipt["path"]) == path and wire._sha(raw) == receipt["sha256"]
                      and path.read_bytes() == raw, "ADOPTED_PHASE_MODULE_SOURCE_MISMATCH " + role)
        targets.extend(_pin_functions(module, path, raw, PROJECT_TARGETS.get(role, ())))
    wire._require(getattr(initial.executor, "capture_consumption_snapshot", None)
                  is modules["snapshot"].capture_consumption_snapshot,
                  "ORIGINAL_CONSUMPTION_CAPTURE_LINK_CHANGED")
    wire._require(modules["progress"].PHASES == initial.executor.PHASES
                  == ("initializer", "hjb", "kfe", "aggregate", "at_tax", "reply"), "ORIGINAL_PHASE_ORDER_CHANGED")
    reply = modules["adapter"].OriginHouseholdReply
    wire._require(isinstance(reply, type) and is_dataclass(reply) and reply.__module__ == names["adapter"]
                  and tuple(field.name for field in fields(reply)) == REPLY_FIELDS
                  and fields(reply)[-1].kw_only is True and fields(reply)[-1].default is None,
                  "ORIGINAL_REPLY_SCHEMA_CHANGED")
    external, native = _external_targets(modules, environment_files)
    return dict(schema="CH5_PROVINCIAL_PHASE_DEFINITION_READBACK_V1",
        preparation_sha256=prepared.execution_sha256, driver_backend_pins=[list(row) for row in pins],
        original_phase_order=list(initial.executor.PHASES), adopted_phase_definitions=targets,
        numerical_dependency_definitions=external, numerical_extension_bindings=native,
        original_reply_fields=list(REPLY_FIELDS),
        pinned_loaded_modules=len(bound), scientific_calls=0, complete_runtime_dependency_closure=False,
        **dict.fromkeys(initial.run_plan.FALSE_FLAGS, False))
