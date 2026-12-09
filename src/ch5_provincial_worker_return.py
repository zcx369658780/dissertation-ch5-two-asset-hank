"""Prepare the original first-round backend and bind supplied phase returns."""
import base64
from dataclasses import dataclass, field
from importlib import import_module

import numpy as np

import ch5_provincial_phase_definitions as definitions

initial = definitions.initial
wire = initial.run_plan.wire
SCHEMA = "CH5_PROVINCIAL_SUPPLIED_PHASE_RETURN_V1"
SCOPE = "UNADMITTED_INITIAL_PHASE_RETURN"
SCALAR_FIELDS = ("ct", "household_lt", "at", "bt", "at_tax")


@dataclass(frozen=True, eq=False, init=False)
class PreparedInitialPhaseWorker:
    origin: initial.PreparedInitialOriginExecution
    phase_definitions_sha256: str
    _backend: object
    _guard: object
    runtime_admitted: bool = field(default=False, init=False)

    def __init__(self, *_args, **_kwargs):
        raise ValueError("INITIAL_PHASE_WORKER_FACTORY_REQUIRED")

    def check(self):
        _check(self)


def prepare_initial_phase_worker(prepared, origin_index, finder, *, environment_files):
    """Construct an original backend for one selected, already-bound request."""
    readback = definitions.verify_prepared_phase_definitions(prepared, finder,
                                                             environment_files=environment_files)
    wire._require(type(origin_index) is int, "SELECTED_INITIAL_ORIGIN_REQUIRED")
    origin = next((item for item in prepared.origins if item.binding.origin_index == origin_index), None)
    wire._require(origin is not None and origin.request is prepared.plan.requests[origin_index],
                  "ORIGINAL_SELECTED_REQUEST_REQUIRED")
    verified = prepared.plan.worker_inputs.verified_source
    modules = {role: import_module(name) for role, name in definitions.ROLE_MODULES.items()}
    guard = initial.capture_initial_origin_guard(origin, modules=modules, np=np)
    backend = initial.executor._OriginalHABackend(
        modules, np, origin.grid, origin.params, origin.numerics, origin.binding,
        source_root=verified.root, expected_consumer_manifest_sha256=verified.declaration_sha256,
    )
    backend.prepare(origin.request)
    # The number of already-imported modules is an observation of this process.
    # Only the selected definitions and bound inputs identify the return format.
    bound = {key: readback[key] for key in (
        "preparation_sha256", "driver_backend_pins", "original_phase_order", "adopted_phase_definitions",
        "numerical_dependency_definitions", "numerical_extension_bindings", "original_reply_fields")}
    worker = object.__new__(PreparedInitialPhaseWorker)
    for name, value in (("origin", origin), ("phase_definitions_sha256", wire._sha(wire._canonical(bound))),
                        ("_backend", backend), ("_guard", guard)):
        object.__setattr__(worker, name, value)
    worker.check()
    return worker


def _check(worker):
    wire._require(type(worker) is PreparedInitialPhaseWorker and worker.runtime_admitted is False,
                  "UNADMITTED_INITIAL_PHASE_WORKER_REQUIRED")
    origin, backend = worker.origin, worker._backend
    wire._require(type(worker._guard) is initial.ExternalStateGuard
                  and type(backend) is initial.executor._OriginalHABackend and backend.request is origin.request
                  and backend.inputs is origin.request.inputs and backend.binding is origin.binding
                  and backend.grid_sha256 == origin.request.context.grid_sha256,
                  "ORIGINAL_PREPARED_BACKEND_CHANGED")
    backend.check_identity()
    worker._guard.check(request=origin.request, grid=origin.grid, params=origin.params,
                        numerics=origin.numerics, binding=origin.binding, modules=backend.modules, np=np)


def _codec(worker):
    adapter = worker._backend.modules["adapter"]
    snapshots = import_module(definitions.MULTI + "outer_consumption_snapshot")
    wire._require(initial.executor.capture_consumption_snapshot is snapshots.capture_consumption_snapshot,
                  "ORIGINAL_CONSUMPTION_CAPTURE_LINK_CHANGED")
    return adapter, snapshots


def _identity(worker):
    origin = worker.origin
    return dict(origin_index=origin.request.origin_index, origin_execution_sha256=origin.execution_sha256,
                phase_definitions_sha256=worker.phase_definitions_sha256)


def encode_initial_phase_return(worker, reply):
    """Bind a supplied original reply to the selected request and raw C/g/weight."""
    _check(worker)
    origin = worker.origin
    request = origin.request
    adapter, snapshots = _codec(worker)
    wire._require(type(reply) is adapter.OriginHouseholdReply and reply.request is request
                  and reply.initializer_inputs is request.inputs and reply.hjb_inputs is request.inputs,
                  "PROVINCIAL_RETURN_SAME_REQUEST_REQUIRED")
    wire._require(reply.converged is True and type(reply.units) is str and reply.units == adapter.UNSCALED_STATS
                  and type(reply.post_grid_sha256) is str and reply.post_grid_sha256 == request.context.grid_sha256,
                  "PROVINCIAL_RETURN_GRID_UNITS_CONVERGENCE_MISMATCH")
    snapshot = reply.consumption_snapshot
    snapshots.require_consumption_snapshot_binding(snapshot, request, request.context.grid_sha256)
    wire._require(snapshot.consumption.shape == request.context.grid_shape, "PROVINCIAL_RETURN_GRID_SHAPE_MISMATCH")
    snapshot_raw = snapshots.encode_consumption_snapshot(snapshot, np=np)
    values = {key: adapter._scalar(getattr(reply, key)) for key in SCALAR_FIELDS}
    body = dict(schema=SCHEMA, scope=SCOPE, **_identity(worker),
        post_grid_sha256=reply.post_grid_sha256, converged=True, units=reply.units, reply=values,
        snapshot_bytes=len(snapshot_raw), snapshot_sha256=wire._sha(snapshot_raw),
        snapshot_b64=base64.b64encode(snapshot_raw).decode("ascii"),
        **dict.fromkeys(initial.run_plan.FALSE_FLAGS, False))
    return wire._bytes(wire._canonical(body))


def decode_initial_phase_return(worker, raw, *, expected_sha256):
    """Rebind the stored raw data to the receiving request through the original codec."""
    _check(worker)
    wire._bytes(raw)
    wire._require(wire._sha(raw) == wire._digest(expected_sha256), "PROVINCIAL_RETURN_DIGEST_MISMATCH")
    body = wire._json(raw)
    wire._require(type(body) is dict and set(body) == {
        "schema", "scope", "origin_index", "origin_execution_sha256", "phase_definitions_sha256",
        "post_grid_sha256", "converged", "units", "reply", "snapshot_bytes", "snapshot_sha256",
        "snapshot_b64", *initial.run_plan.FALSE_FLAGS}, "EXACT_PROVINCIAL_RETURN_FIELDS_REQUIRED")
    wire._require(body["schema"] == SCHEMA and body["scope"] == SCOPE
                  and all(body[flag] is False for flag in initial.run_plan.FALSE_FLAGS),
                  "UNADMITTED_PROVINCIAL_RETURN_REQUIRED")
    wire._require(type(body["origin_index"]) is int
                  and all(body[key] == value for key, value in _identity(worker).items()),
                  "PROVINCIAL_RETURN_BINDING_OR_BYTES_MISMATCH")
    wire._require(type(body["reply"]) is dict and set(body["reply"]) == set(SCALAR_FIELDS),
                  "EXACT_PROVINCIAL_RETURN_SCALARS_REQUIRED")
    adapter, snapshots = _codec(worker)
    request = worker.origin.request
    snapshot_raw = wire._unbase64(body["snapshot_b64"], body["snapshot_bytes"])
    wire._require(wire._sha(snapshot_raw) == wire._digest(body["snapshot_sha256"]),
                  "PROVINCIAL_RETURN_SNAPSHOT_DIGEST_MISMATCH")
    snapshot = snapshots.decode_consumption_snapshot(snapshot_raw, request, np=np)
    reply = adapter.OriginHouseholdReply(request, request.inputs, request.inputs, body["post_grid_sha256"],
        **body["reply"], converged=body["converged"], units=body["units"], consumption_snapshot=snapshot)
    wire._require(encode_initial_phase_return(worker, reply) == raw, "PROVINCIAL_RETURN_BINDING_OR_BYTES_MISMATCH")
    return reply
