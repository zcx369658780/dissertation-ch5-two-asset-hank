"""Decode sealed net-wage payloads into the existing HA input container.

This is structural interface compatibility, not a producer observation or a
scientific permission. The existing pending-evidence gate remains closed.
No wage function, initializer, household solver or numerical kernel is called.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from math import isfinite

from .temp31_wage_evidence_preflight import (
    MAX_BYTES, PendingWageEnvelope, WageInvocationContext,
    require_scientific_consumer_ready,
)
from .outer_saved_wage_observation import (
    SavedOuterWageObservation, decode_saved_json, validate_saved_outer_wage_observation,
)
from .temp31_binding_skeleton import BindingContext

STRUCTURE_ONLY = 'PRODUCTION_WAGE_PAYLOAD_STRUCTURE_ONLY_NOT_EXECUTION_OR_ACCEPTANCE'


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def _validated_wages(envelope: PendingWageEnvelope, raw: bytes) -> tuple[float, ...]:
    _require(type(envelope) is PendingWageEnvelope, 'PENDING_WAGE_ENVELOPE_REQUIRED')
    _require(type(envelope.context) is WageInvocationContext, 'INVALID_WAGE_CONTEXT')
    envelope.context.__post_init__()
    envelope.__post_init__()
    _require(envelope.scope == 'PENDING_INVOCATION_NOT_EXECUTION_VERIFIED'
             and envelope.producer_invocation_verified is False
             and envelope.consumer_ready is False and envelope.model_activation is False,
             'PENDING_SCOPE_OR_QUALIFICATION_CHANGED')
    snapshot = next(p for p in envelope.inputs if p.role == 'generation_snapshot')
    _require(snapshot.sha256 == envelope.context.input_snapshot_sha256,
             'GENERATION_SNAPSHOT_IDENTITY_MISMATCH')
    _require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, 'SEALED_WAGE_BYTES_REQUIRED')
    _require(len(raw) == envelope.output_byte_count
             and hashlib.sha256(raw).hexdigest() == envelope.output_sha256,
             'WAGE_OUTPUT_IDENTITY_MISMATCH')

    def nonfinite(_value: str) -> None:
        raise ValueError('NONFINITE_WAGE')

    try:
        values = json.loads(raw.decode('utf-8'), parse_constant=nonfinite)
        _require(type(values) is list and len(values) == len(envelope.context.province_order),
                 'WAGE_OUTPUT_SHAPE_MISMATCH')
        _require(all(type(value) in (int, float) for value in values), 'NUMERIC_WAGE_VECTOR_REQUIRED')
        wages = tuple(float(value) for value in values)
    except (UnicodeError, OverflowError, RecursionError) as exc:
        raise ValueError('INVALID_WAGE_ENCODING') from exc
    _require(all(isfinite(value) and value > 0.0 for value in wages),
             'CURRENT_CONSUMER_REQUIRES_POSITIVE_FINITE_WAGES')
    return wages


@dataclass(frozen=True, init=False)
class ProductionWageRecord:
    """A real-valued payload view; its execution/acceptance status stays false."""

    envelope: PendingWageEnvelope
    output_bytes: bytes
    effective_wages_by_origin: tuple[float, ...]
    scope: str = field(default=STRUCTURE_ONLY, init=False)
    producer_invocation_verified: bool = field(default=False, init=False)
    consumer_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)
    saved_observation: SavedOuterWageObservation | None = field(default=None, init=False)

    def __init__(self, *_args: object, **_kwargs: object):
        raise ValueError('PRODUCTION_WAGE_PAYLOAD_FACTORY_REQUIRED')

    @property
    def context_id(self) -> str:
        return self.envelope.context.context_id

    @property
    def province_order(self) -> tuple[str, ...]:
        return self.envelope.context.province_order

    @property
    def entering_iteration(self) -> int:
        return self.envelope.context.entering_iteration


def adapt_production_wage_payload(
    envelope: PendingWageEnvelope, net_wage_output: bytes, *,
    expected_context: WageInvocationContext,
) -> ProductionWageRecord:
    """Bind the existing context and exact UTF-8 JSON wage-vector bytes.

    Input is a flat JSON array in the envelope's source-province order. Values
    are neither rounded, repriced, retaxed nor promoted to verified execution.
    """
    _require(type(expected_context) is WageInvocationContext, 'EXPECTED_WAGE_CONTEXT_REQUIRED')
    expected_context.__post_init__()
    wages = _validated_wages(envelope, net_wage_output)
    _require(envelope.context == expected_context, 'WAGE_CONTEXT_MISMATCH')
    record = object.__new__(ProductionWageRecord)
    for name, value in (
        ('envelope', envelope), ('output_bytes', net_wage_output),
        ('effective_wages_by_origin', wages), ('scope', STRUCTURE_ONLY),
        ('producer_invocation_verified', False), ('consumer_ready', False),
        ('scientific_acceptance', False), ('model_activation', False),
        ('saved_observation', None),
    ):
        object.__setattr__(record, name, value)
    return record


def validate_production_wage_record(record: ProductionWageRecord) -> tuple[float, ...]:
    """Recheck data identity without invoking or recomputing its producer."""
    _require(type(record) is ProductionWageRecord, 'EXACT_PRODUCTION_WAGE_RECORD_REQUIRED')
    _require(record.scope == STRUCTURE_ONLY and all(getattr(record, name) is False for name in
             ('producer_invocation_verified', 'consumer_ready', 'scientific_acceptance', 'model_activation')),
             'STRUCTURAL_RECORD_CANNOT_GRANT_QUALIFICATION')
    wages = _validated_wages(record.envelope, record.output_bytes)
    _require(type(record.effective_wages_by_origin) is tuple
             and record.effective_wages_by_origin == wages, 'WAGE_PAYLOAD_CHANGED')
    if record.saved_observation is not None:
        observation = validate_saved_outer_wage_observation(record.saved_observation)
        _require(observation.context == record.envelope.context
                 and observation.inputs == record.envelope.inputs
                 and observation.output_bytes == record.output_bytes,
                 'SAVED_OBSERVATION_WAGE_BINDING_MISMATCH')
    return wages


def require_production_wage_consumer_ready(record: ProductionWageRecord) -> None:
    """Keep the pre-existing scientific gate separate from input typing."""
    validate_production_wage_record(record)
    require_scientific_consumer_ready(record.envelope)


def bind_saved_production_wage_observation(record, observation):
    """Return the same record type with saved consistency evidence, not readiness."""
    validate_production_wage_record(record)
    validate_saved_outer_wage_observation(observation)
    _require(record.saved_observation is None, 'SAVED_OBSERVATION_ALREADY_BOUND')
    bound = adapt_production_wage_payload(record.envelope, record.output_bytes,
                                        expected_context=record.envelope.context)
    object.__setattr__(bound, 'saved_observation', observation)
    validate_production_wage_record(bound)
    return bound


@dataclass(frozen=True, init=False)
class PendingWageConsumerBinding:
    """Declared target only: no Owner permission, live claim or admission token."""
    record: ProductionWageRecord
    context: BindingContext
    origin_index: int
    entering_snapshot: bytes
    consumer_manifest: bytes
    binding_sha256: str
    scope: str = field(default='PENDING_WAGE_TARGET_ONLY_NOT_PERMISSION', init=False)
    consumer_ready: bool = field(default=False, init=False)
    permission_granted: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)

    def __init__(self, *_args, **_kwargs):
        raise ValueError('PENDING_CONSUMER_BINDING_FACTORY_REQUIRED')


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode()


def _target_summary(record, context, index, snapshot, manifest):
    from dataclasses import asdict
    return dict(observation_sha256=record.saved_observation.receipt_sha256,
        wage_output_sha256=_sha(record.output_bytes), context=asdict(context), origin_index=index,
        entering_snapshot_sha256=_sha(snapshot), declared_consumer_manifest_sha256=_sha(manifest),
        manifest_semantics='DECLARED_FILES_ONLY_NO_CONTENT_OR_CLOSURE_VERIFICATION',
        scope='PENDING_WAGE_TARGET_ONLY_NOT_PERMISSION')


def prepare_pending_wage_consumer_binding(record, context, entering_snapshot, *, origin_index, consumer_manifest):
    """Bind evidence to a target without reading source files or minting a grant."""
    wages = validate_production_wage_record(record)
    _require(record.saved_observation is not None, 'SAVED_WAGE_OBSERVATION_REQUIRED')
    _require(type(context) is BindingContext, 'EXACT_BINDING_CONTEXT_REQUIRED')
    context.__post_init__()
    _require(context.context_id == record.context_id and context.province_order == record.province_order
             and context.entering_iteration == record.entering_iteration
             and context.source_bundle_sha256 == record.envelope.source_bundle_sha256,
             'PENDING_CONSUMER_CONTEXT_MISMATCH')
    _require(type(origin_index) is int and 0 <= origin_index < len(wages), 'PENDING_CONSUMER_ORIGIN_REQUIRED')
    rows = decode_saved_json(entering_snapshot)
    _require(_sha(entering_snapshot) == context.snapshot_sha256 and type(rows) is list
             and len(rows) == len(wages) and all(type(row) is dict for row in rows)
             and tuple(row.get('name') for row in rows) == context.province_order,
             'PENDING_ENTERING_SNAPSHOT_MISMATCH')
    for i, row in enumerate(rows):
        _require(all(type(row.get(k)) in (int, float) and isfinite(row[k])
                     for k in ('rah', 'rb', 'Tt', 'rb_gap', 'w'))
                 and row['w'] == wages[i], 'PENDING_CONSUMER_PRICE_OR_WAGE_MISMATCH')
    manifest = decode_saved_json(consumer_manifest)
    _require(type(manifest) is dict and set(manifest) == {'kind', 'files'}
             and manifest['kind'] == 'DECLARED_CONSUMER_SOURCE_MANIFEST_NOT_VERIFIED'
             and type(manifest['files']) is list and bool(manifest['files']),
             'DECLARED_CONSUMER_MANIFEST_REQUIRED')
    paths = []
    for item in manifest['files']:
        _require(type(item) is dict and set(item) == {'path', 'sha256', 'byte_count'},
                 'DECLARED_CONSUMER_FILE_SHAPE')
        path, digest = item['path'], item['sha256']
        _require(type(path) is str and bool(path) and not path.startswith('/')
                 and not any(c in path for c in ('\\', ':', '\x00'))
                 and all(part not in ('', '.', '..') for part in path.split('/'))
                 and type(digest) is str and len(digest) == 64
                 and all(c in '0123456789abcdef' for c in digest)
                 and type(item['byte_count']) is int and item['byte_count'] > 0,
                 'DECLARED_CONSUMER_FILE_IDENTITY')
        paths.append(path)
    _require(paths == sorted(set(paths)), 'UNIQUE_ORDERED_CONSUMER_FILE_LABELS_REQUIRED')
    binding = object.__new__(PendingWageConsumerBinding)
    values = dict(record=record, context=context, origin_index=origin_index, entering_snapshot=entering_snapshot,
        consumer_manifest=consumer_manifest, binding_sha256=_sha(_canonical(
            _target_summary(record, context, origin_index, entering_snapshot, consumer_manifest))),
        scope='PENDING_WAGE_TARGET_ONLY_NOT_PERMISSION', consumer_ready=False,
        permission_granted=False, scientific_acceptance=False, model_activation=False)
    for key, value in values.items():
        object.__setattr__(binding, key, value)
    return binding


def require_pending_wage_consumer_ready(binding):
    _require(type(binding) is PendingWageConsumerBinding, 'EXACT_PENDING_CONSUMER_BINDING_REQUIRED')
    _require(type(binding.scope) is str and binding.scope == 'PENDING_WAGE_TARGET_ONLY_NOT_PERMISSION'
             and all(getattr(binding, key) is False for key in
                     ('consumer_ready', 'permission_granted', 'scientific_acceptance', 'model_activation')),
             'PENDING_BINDING_CANNOT_GRANT_PERMISSION')
    rebuilt = prepare_pending_wage_consumer_binding(binding.record, binding.context, binding.entering_snapshot,
        origin_index=binding.origin_index, consumer_manifest=binding.consumer_manifest)
    _require(rebuilt.binding_sha256 == binding.binding_sha256, 'PENDING_CONSUMER_BINDING_CHANGED')
    raise ValueError('SCOPED_CONSUMER_PERMISSION_NOT_GRANTED')
