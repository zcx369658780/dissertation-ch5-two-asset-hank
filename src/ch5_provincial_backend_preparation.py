"""Prepare original backend data and guards at an unadmitted worker boundary."""
import importlib

import numpy as np

import ch5_provincial_initial_execution as execution


def prepare_original_backend_data(prepared):
    """Run only constructor, prepare and check_identity for selected requests.

    The original phase driver and every numerical backend phase remain dormant.
    Backend objects stay local. The returned rows contain preparation evidence.
    """
    wire = execution.run_plan.wire
    wire._require(type(prepared) is execution.PreparedInitialProvincialExecution
                  and all(getattr(prepared, flag) is False for flag in execution.run_plan.FALSE_FLAGS),
                  "UNADMITTED_INITIAL_EXECUTION_REQUIRED")
    verified = prepared.plan.worker_inputs.verified_source
    pins = execution._kernel_code_pins(verified)
    wire._require(pins == prepared.kernel_code_pins, "PREPARED_KERNEL_CODE_PINS_CHANGED")
    executor = execution.executor
    modules = {}
    for role, relative in executor.SOURCE_ROLES.items():
        name = relative.removeprefix("src/").removesuffix(".py").replace("/", ".")
        module = importlib.import_module(name)
        path = verified.root / relative
        wire._require(module.__file__ == str(path) and path.read_bytes() == verified.files[relative],
                      "ORIGINAL_BACKEND_ROLE_SOURCE_MISMATCH")
        modules[role] = module
    rows = []
    for origin, request in zip(prepared.origins, prepared.plan.selected_requests, strict=True):
        wire._require(origin.request is request, "ORIGINAL_SELECTED_REQUEST_REQUIRED")
        guard = execution.capture_initial_origin_guard(origin, modules=modules, np=np)
        backend = executor._OriginalHABackend(
            modules, np, origin.grid, origin.params, origin.numerics, origin.binding,
            source_root=verified.root, expected_consumer_manifest_sha256=verified.declaration_sha256,
        )
        backend.prepare(request)
        backend.check_identity()
        guard.check(request=request, grid=origin.grid, params=origin.params,
                    numerics=origin.numerics, modules=modules, np=np, binding=origin.binding)
        wire._require(backend.request is request and backend.inputs is request.inputs
                      and backend.binding.record is request.inputs.wage_record
                      and backend.consumption_snapshot is None,
                      "ORIGINAL_BACKEND_PREPARATION_CHANGED")
        rows.append(dict(origin_index=request.origin_index, grid_sha256=backend.grid_sha256,
                         same_request=True, same_record=True, source_guard_checked=True,
                         state_guard_checked=True, numerical_phases_called=0))
    wire._require(execution._kernel_code_pins(verified) == pins, "BACKEND_PREPARATION_CODE_CHANGED")
    return tuple(rows)
