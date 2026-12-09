"""Bind precomputed origin replies to one complete outer-loop input batch.

No callback, model invocation, formula evaluation or scientific permission is
provided. Identity checks describe supplied data, not observed HA execution.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from math import isfinite
from numbers import Real

from .one_turn import PreFrozenHouseholdOutputBatch
from .outer_production_wage_bridge import ProductionWageRecord
from .outer_consumption_snapshot import require_consumption_snapshot_binding
from .temp31_binding_skeleton import BindingContext, UNSCALED_STATS
from .temp31_ha_taxfree_bootstrap import (
    NUMERICAL_NET_WAGE_INITIAL_GUESS_NOT_EMPIRICAL, SUPPLIED_INITIAL_NET_WAGE_GUESS, Temp31EffectiveWageRecord,
    Temp31NetWageInputs, netwage_inputs, validate_effective_wage_record,
)
from .temp31_wage_evidence_preflight import MAX_BYTES

SCOPE = 'PRECOMPUTED_BATCH_ROUTING_ONLY_NOT_HA_EXECUTION_OR_ACCEPTANCE'
WageRecord = Temp31EffectiveWageRecord | ProductionWageRecord


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def _scalar(value: object) -> float:
    _require(not isinstance(value, bool) and isinstance(value, Real), 'FINITE_REAL_SCALAR_REQUIRED')
    try:
        result = float(value)
    except (ValueError, OverflowError) as exc:
        raise ValueError('FINITE_REAL_SCALAR_REQUIRED') from exc
    _require(isfinite(result), 'FINITE_REAL_SCALAR_REQUIRED')
    return result


def _snapshot(context: BindingContext, raw: bytes) -> tuple[dict, ...]:
    _require(type(context) is BindingContext, 'EXACT_BINDING_CONTEXT_REQUIRED')
    context.__post_init__()
    _require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, 'SEALED_ENTERING_SNAPSHOT_REQUIRED')
    _require(hashlib.sha256(raw).hexdigest() == context.snapshot_sha256,
             'ENTERING_SNAPSHOT_IDENTITY_MISMATCH')

    def unique(pairs):
        result = {}
        for key, value in pairs:
            _require(key not in result, 'DUPLICATE_SNAPSHOT_KEY')
            result[key] = value
        return result

    def nonfinite(_value):
        raise ValueError('NONFINITE_SNAPSHOT_VALUE')

    try:
        rows = json.loads(raw.decode('utf-8'), object_pairs_hook=unique, parse_constant=nonfinite)
    except (UnicodeError, RecursionError) as exc:
        raise ValueError('INVALID_SNAPSHOT_ENCODING') from exc
    _require(type(rows) is list and len(rows) == len(context.province_order), 'SNAPSHOT_AXIS_MISMATCH')
    for index, row in enumerate(rows):
        _require(type(row) is dict and row.get('name') == context.province_order[index],
                 'SNAPSHOT_ORIGIN_ORDER_MISMATCH')
        _require(all(key in row for key in ('rah', 'rb', 'Tt', 'rb_gap')), 'MISSING_ORIGIN_INPUT')
        for key in ('rah', 'rb', 'Tt', 'rb_gap'):
            _scalar(row[key])
    return tuple(rows)


def _wages(context: BindingContext, record: WageRecord) -> tuple[float, ...]:
    if type(record) is Temp31EffectiveWageRecord:
        _require(record.semantics in (NUMERICAL_NET_WAGE_INITIAL_GUESS_NOT_EMPIRICAL,
                                     SUPPLIED_INITIAL_NET_WAGE_GUESS),
                 'LEGACY_SYNTHETIC_WAGE_NOT_PRODUCTION_INPUT')
    else:
        _require(type(record) is ProductionWageRecord, 'SUPPORTED_WAGE_RECORD_REQUIRED')
    wages = validate_effective_wage_record(record)
    if type(record) is ProductionWageRecord:
        _require(record.envelope.context.source_bundle_sha256 == context.source_bundle_sha256,
                 'WAGE_SOURCE_BUNDLE_MISMATCH')
    _require(record.context_id == context.context_id
             and record.province_order == context.province_order
             and record.entering_iteration == context.entering_iteration,
             'WAGE_CONTEXT_ORDER_OR_TURN_MISMATCH')
    return wages


@dataclass(frozen=True)
class OriginHouseholdRequest:
    context: BindingContext
    origin_index: int
    inputs: Temp31NetWageInputs
    transfer_income: float
    borrowing_rate_gap: float


@dataclass(frozen=True, init=False)
class PreparedHouseholdBatch:
    context: BindingContext
    entering_snapshot: bytes
    wage_record: WageRecord
    requests: tuple[OriginHouseholdRequest, ...]
    scope: str = field(default=SCOPE, init=False)
    consumer_ready: bool = field(default=False, init=False)
    real_execution_enabled: bool = field(default=False, init=False)
    formal_ha_accepted: bool = field(default=False, init=False)

    def __init__(self, *_args, **_kwargs):
        raise ValueError('PREPARED_BATCH_FACTORY_REQUIRED')


@dataclass(frozen=True)
class OriginHouseholdReply:
    request: OriginHouseholdRequest
    initializer_inputs: Temp31NetWageInputs
    hjb_inputs: Temp31NetWageInputs
    post_grid_sha256: str
    ct: float
    household_lt: float
    at: float
    bt: float
    at_tax: float
    converged: bool
    units: str = UNSCALED_STATS
    consumption_snapshot: object | None = field(default=None, kw_only=True)


@dataclass(frozen=True, init=False)
class AssembledHouseholdBatch:
    prepared: PreparedHouseholdBatch
    household_outputs: PreFrozenHouseholdOutputBatch
    consumption_snapshots: tuple[object | None, ...]
    scope: str = field(default=SCOPE, init=False)
    consumer_ready: bool = field(default=False, init=False)
    real_execution_enabled: bool = field(default=False, init=False)
    formal_ha_accepted: bool = field(default=False, init=False)

    def __init__(self, *_args, **_kwargs):
        raise ValueError('ASSEMBLED_BATCH_FACTORY_REQUIRED')


def _make(cls, **values):
    result = object.__new__(cls)
    for name, definition in cls.__dataclass_fields__.items():
        object.__setattr__(result, name, values[name] if name in values else definition.default)
    return result


def _validate_prepared(prepared: PreparedHouseholdBatch) -> None:
    _require(type(prepared) is PreparedHouseholdBatch, 'EXACT_PREPARED_BATCH_REQUIRED')
    _require(prepared.scope == SCOPE and prepared.consumer_ready is False
             and prepared.real_execution_enabled is False and prepared.formal_ha_accepted is False,
             'ROUTING_CANNOT_GRANT_SCIENTIFIC_QUALIFICATION')
    context = prepared.context
    rows = _snapshot(context, prepared.entering_snapshot)
    wages = _wages(context, prepared.wage_record)
    _require(type(prepared.requests) is tuple and len(prepared.requests) == len(rows),
             'INCOMPLETE_ORIGIN_REQUESTS')
    for index, request in enumerate(prepared.requests):
        _require(type(request) is OriginHouseholdRequest and request.context is context
                 and type(request.origin_index) is int and request.origin_index == index,
                 'REQUEST_ORIGIN_OR_CONTEXT_MISMATCH')
        inputs = request.inputs
        _require(type(inputs) is Temp31NetWageInputs
                 and inputs.wage_record is prepared.wage_record
                 and type(inputs.origin_index) is int and inputs.origin_index == index
                 and inputs.expected_context_id == context.context_id
                 and inputs.expected_province_order == context.province_order,
                 'REQUEST_WAGE_BINDING_MISMATCH')
        _require(_scalar(inputs.r_a) == _scalar(rows[index]['rah'])
                 and _scalar(inputs.r_b) == _scalar(rows[index]['rb'])
                 and _scalar(request.transfer_income) == _scalar(rows[index]['Tt'])
                 and _scalar(request.borrowing_rate_gap) == _scalar(rows[index]['rb_gap']),
                 'REQUEST_PRICE_OR_TRANSFER_CHANGED')
        _require(inputs.wages.shape == (1,) and inputs.labor_weights.shape == (1,)
                 and not inputs.wages.flags.writeable and not inputs.labor_weights.flags.writeable
                 and _scalar(inputs.wages[0]) == wages[index]
                 and _scalar(inputs.labor_weights[0]) == 1.0, 'REQUEST_WAGE_OR_WEIGHT_CHANGED')


def prepare_household_batch(
    context: BindingContext, entering_snapshot: bytes, wage_record: WageRecord,
) -> PreparedHouseholdBatch:
    """Prepare original input containers from a supplied snapshot; no HA call."""
    rows = _snapshot(context, entering_snapshot)
    _wages(context, wage_record)
    requests = tuple(OriginHouseholdRequest(
        context, index, netwage_inputs(wage_record, origin_index=index,
            r_a=_scalar(row['rah']), r_b=_scalar(row['rb']),
            expected_context_id=context.context_id, expected_province_order=context.province_order),
        _scalar(row['Tt']), _scalar(row['rb_gap'])) for index, row in enumerate(rows))
    result = _make(PreparedHouseholdBatch, context=context, entering_snapshot=entering_snapshot,
                   wage_record=wage_record, requests=requests)
    _validate_prepared(result)
    return result


def assemble_household_batch(
    prepared: PreparedHouseholdBatch, replies: tuple[OriginHouseholdReply, ...],
) -> AssembledHouseholdBatch:
    """Validate all supplied replies before creating the existing numeric batch.

    Same-input and grid identities are reply declarations, not runtime proof.
    Ct/Lt/At/Bt/AtTax are copied as given; no population or tax factor is used.
    """
    _validate_prepared(prepared)
    _require(type(replies) is tuple and len(replies) == len(prepared.requests),
             'COMPLETE_PRECOMPUTED_REPLIES_REQUIRED')
    columns = {name: [] for name in ('ct', 'household_lt', 'at', 'bt', 'at_tax')}
    snapshots = []
    for index, reply in enumerate(replies):
        _require(type(reply) is OriginHouseholdReply
                 and reply.request is prepared.requests[index], 'REPLY_ORIGIN_IDENTITY_MISMATCH')
        _require(reply.initializer_inputs is reply.request.inputs
                 and reply.hjb_inputs is reply.request.inputs, 'INITIALIZER_HJB_INPUT_IDENTITY_MISMATCH')
        _require(type(reply.post_grid_sha256) is str
                 and reply.post_grid_sha256 == prepared.context.grid_sha256, 'RETURN_GRID_IDENTITY_MISMATCH')
        _require(type(reply.units) is str and reply.units == UNSCALED_STATS,
                 'UNSCALED_HOUSEHOLD_OUTPUTS_REQUIRED')
        _require(reply.converged is True, 'ORIGINAL_HOUSEHOLD_CONVERGENCE_REQUIRED')
        if reply.consumption_snapshot is not None:
            require_consumption_snapshot_binding(
                reply.consumption_snapshot, reply.request, reply.post_grid_sha256)
        snapshots.append(reply.consumption_snapshot)
        for name in columns:
            columns[name].append(_scalar(getattr(reply, name)))
    diagnostics = tuple({'scope': SCOPE, 'origin': prepared.context.province_order[index],
        'origin_index': index, 'iteration': prepared.context.entering_iteration,
        'entering_snapshot_sha256': prepared.context.snapshot_sha256,
        'scientific_execution_verified': False} for index in range(len(replies)))
    outputs = PreFrozenHouseholdOutputBatch(**columns,
        converged=tuple(reply.converged for reply in replies), diagnostics=diagnostics)
    return _make(AssembledHouseholdBatch, prepared=prepared, household_outputs=outputs,
                 consumption_snapshots=tuple(snapshots))
