"""31-province candidate bytes, not an A replay or an executable worker entry.

Preserves complete caller-supplied snapshots and component bytes. Reconstructs
scalar views and, for a supplied later-round envelope, the existing pending
wage record only. No scientific objects, source loader, OS backend or grant.
"""
from dataclasses import asdict, dataclass, field
import base64
import hashlib
import json
from math import isfinite

from .province_contracts import PROVINCE_ORDER
from .temp31_binding_skeleton import BindingContext
from . import temp31_wage_evidence_preflight as pre
from . import outer_production_wage_bridge as wages

SCHEMA = 'CH5_PROVINCIAL_CANDIDATE_INPUT_TRANSPORT_V1'
SCOPE = 'COMPLETE_CANDIDATE_BYTES_NOT_WORKER_STARTUP_OR_RUN_AUTHORITY'
COMPONENT_ROLES = tuple(sorted((*pre.WAGE_INPUT_ROLES, 'net_wage_output', 'grid_artifact',
    'economic_parameters', 'numerical_controls', 'source_declaration', 'input_lineage')))
FALSE_FLAGS = ('producer_invocation_verified', 'consumer_ready', 'runtime_admitted',
               'scientific_acceptance', 'model_activation')
MAX_COMPONENT_BYTES = pre.MAX_BYTES
MAX_TRANSPORT_BYTES = 2 * 1024 * 1024  # Parser cap, not a scientific resource grant.


def _require(ok, code):
    if not ok:
        raise ValueError(code)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _digest(value):
    _require(type(value) is str and len(value) == 64 and all(c in '0123456789abcdef' for c in value), 'DIGEST_REQUIRED')
    return value


def _text(value):
    _require(type(value) is str and bool(value.strip()), 'EXPLICIT_UNIT_REFERENCE_REQUIRED')


def _bytes(value):
    _require(type(value) is bytes and 0 < len(value) <= MAX_COMPONENT_BYTES, 'BOUNDED_COMPONENT_BYTES_REQUIRED')
    return value


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def _json(raw):
    def unique(pairs):
        d = {}
        for k, v in pairs:
            _require(k not in d, 'DUPLICATE_INPUT_KEY')
            d[k] = v
        return d

    def number(value):
        result = float(value)
        _require(isfinite(result), 'NONFINITE_INPUT_VALUE')
        return result

    def constant(_value):
        raise ValueError('NONFINITE_INPUT_VALUE')

    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=unique, parse_float=number, parse_constant=constant)
    except (UnicodeError, RecursionError, json.JSONDecodeError) as error:
        raise ValueError('INVALID_INPUT_JSON') from error


def _unbase64(value, expected_size):
    _require(type(value) is str and type(expected_size) is int and 0 < expected_size <= MAX_COMPONENT_BYTES,
             'BOUNDED_BASE64_COMPONENT_REQUIRED')
    _require(len(value) == 4 * ((expected_size + 2) // 3), 'BASE64_COMPONENT_SIZE_MISMATCH')
    try:
        raw = base64.b64decode(value, validate=True)
    except ValueError as error:
        raise ValueError('INVALID_INPUT_BASE64') from error
    _require(len(raw) == expected_size and base64.b64encode(raw).decode('ascii') == value, 'NONCANONICAL_BASE64_COMPONENT')
    return raw


@dataclass(frozen=True)
class ProvincialInputContext:
    year: int
    binding_context: BindingContext
    wage_source_root_sha256: str
    units_reference: str

    def __post_init__(self):
        _require(type(self.year) is int and self.year in (2022, 2017), 'SELECTED_REFERENCE_YEAR_REQUIRED')
        _require(type(self.binding_context) is BindingContext, 'EXACT_BINDING_CONTEXT_REQUIRED')
        self.binding_context.__post_init__()
        _require(self.binding_context.province_order == PROVINCE_ORDER, 'CANONICAL_31_PROVINCES_REQUIRED')
        _digest(self.wage_source_root_sha256)
        _text(self.units_reference)


@dataclass(frozen=True)
class PinnedInputComponent:
    role: str
    data: bytes
    sha256: str

    def __post_init__(self):
        _require(type(self.role) is str and self.role in COMPONENT_ROLES, 'UNKNOWN_COMPONENT_ROLE')
        _require(_sha(_bytes(self.data)) == _digest(self.sha256), 'COMPONENT_EXTERNAL_PIN_MISMATCH')


@dataclass(frozen=True)
class ProvincialOriginInput:
    origin: str
    origin_index: int
    r_a: float
    r_b: float
    transfer_income: float
    borrowing_rate_gap: float
    net_effective_wage: float
    labor_weight: float


def _complete(context, snapshot, components):
    _require(type(context) is ProvincialInputContext, 'EXACT_PROVINCIAL_CONTEXT_REQUIRED')
    context.__post_init__()
    _require(_sha(_bytes(snapshot)) == context.binding_context.snapshot_sha256, 'ENTERING_SNAPSHOT_PIN_MISMATCH')
    _require(type(components) is tuple and all(type(c) is PinnedInputComponent for c in components)
             and tuple(c.role for c in components) == COMPONENT_ROLES, 'COMPLETE_ORDERED_COMPONENTS_REQUIRED')
    for c in components:
        c.__post_init__()
    rows = _json(snapshot)
    _require(type(rows) is list and len(rows) == 31, 'COMPLETE_31_SNAPSHOT_REQUIRED')
    output = _json(next(c.data for c in components if c.role == 'net_wage_output'))
    _require(type(output) is list and len(output) == 31, 'COMPLETE_31_NET_WAGES_REQUIRED')
    origins = []
    for index, (name, row, wage) in enumerate(zip(PROVINCE_ORDER, rows, output)):
        _require(type(row) is dict and row.get('name') == name and type(row.get('year')) is int
                 and row['year'] == context.year, 'SNAPSHOT_PROVINCE_OR_YEAR_MISMATCH')
        values = tuple(row.get(k) for k in ('rah', 'rb', 'Tt', 'rb_gap', 'w', 'labor_weight'))
        _require(all(type(v) is float and isfinite(v) for v in values), 'EXPLICIT_FINITE_FLOAT_INPUTS_REQUIRED')
        _require(type(wage) in (int, float), 'FINITE_NET_WAGE_REQUIRED')
        try:
            wage = float(wage)
        except OverflowError as error:
            raise ValueError('FINITE_NET_WAGE_REQUIRED') from error
        _require(isfinite(wage) and wage > 0 and wage.hex() == values[4].hex(), 'NET_WAGE_SNAPSHOT_MISMATCH')
        _require(values[5] == 1.0, 'EXISTING_NET_WAGE_LABOR_WEIGHT_REQUIRED')
        origins.append(ProvincialOriginInput(name, index, *values))
    return tuple(origins)


def encode_provincial_input_transport(context, entering_snapshot, components):
    """Require all real inputs explicitly; never fill a missing province/value."""
    _complete(context, entering_snapshot, components)
    body = dict(schema=SCHEMA, scope=SCOPE, context=asdict(context),
                entering_snapshot_b64=base64.b64encode(entering_snapshot).decode('ascii'),
                entering_snapshot_bytes=len(entering_snapshot), components=[dict(role=c.role,
                    sha256=c.sha256, byte_count=len(c.data), data_b64=base64.b64encode(c.data).decode('ascii')) for c in components],
                **dict.fromkeys(FALSE_FLAGS, False))
    raw = _canonical(dict(body, payload_sha256=_sha(_canonical(body)))) + b'\n'
    _require(len(raw) <= MAX_TRANSPORT_BYTES, 'TRANSPORT_PARSER_SIZE_LIMIT')
    return raw


@dataclass(frozen=True, init=False)
class DecodedProvincialInputBatch:
    context: ProvincialInputContext
    entering_snapshot: bytes
    components: tuple[PinnedInputComponent, ...]
    origins: tuple[ProvincialOriginInput, ...]
    transport_raw: bytes
    transport_sha256: str
    scope: str = field(default=SCOPE, init=False)
    producer_invocation_verified: bool = field(default=False, init=False)
    consumer_ready: bool = field(default=False, init=False)
    runtime_admitted: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)

    def __init__(self, *_args, **_kwargs):
        raise ValueError('PROVINCIAL_TRANSPORT_DECODE_FACTORY_REQUIRED')


def decode_provincial_input_transport(raw, *, expected_sha256, expected_context):
    _require(type(raw) is bytes and 0 < len(raw) <= MAX_TRANSPORT_BYTES, 'BOUNDED_TRANSPORT_BYTES_REQUIRED')
    _require(_sha(raw) == _digest(expected_sha256), 'TRANSPORT_EXTERNAL_PIN_MISMATCH')
    _require(type(expected_context) is ProvincialInputContext, 'EXTERNAL_PROVINCIAL_CONTEXT_REQUIRED')
    expected_context.__post_init__()
    d = _json(raw)
    fields = {'schema', 'scope', 'context', 'entering_snapshot_b64', 'entering_snapshot_bytes', 'components', 'payload_sha256', *FALSE_FLAGS}
    _require(type(d) is dict and set(d) == fields and d['schema'] == SCHEMA and d['scope'] == SCOPE
             and all(d[f] is False for f in FALSE_FLAGS), 'EXACT_UNADMITTED_TRANSPORT_REQUIRED')
    # Canonical byte comparison distinguishes bool/int and int/float context values.
    _require(_canonical(d['context']) == _canonical(asdict(expected_context)), 'TRANSPORT_CONTEXT_MISMATCH')
    body = {k: v for k, v in d.items() if k != 'payload_sha256'}
    _require(_sha(_canonical(body)) == d['payload_sha256'], 'TRANSPORT_PAYLOAD_PIN_MISMATCH')
    rows = d['components']
    _require(type(rows) is list and len(rows) == len(COMPONENT_ROLES), 'COMPLETE_COMPONENT_ROWS_REQUIRED')
    components = []
    for role, row in zip(COMPONENT_ROLES, rows):
        _require(type(row) is dict and set(row) == {'role', 'sha256', 'byte_count', 'data_b64'} and row['role'] == role,
                 'COMPONENT_ORDER_OR_FIELDS_MISMATCH')
        components.append(PinnedInputComponent(role, _unbase64(row['data_b64'], row['byte_count']), row['sha256']))
    components = tuple(components)
    snapshot = _unbase64(d['entering_snapshot_b64'], d['entering_snapshot_bytes'])
    origins = _complete(expected_context, snapshot, components)
    _require(encode_provincial_input_transport(expected_context, snapshot, components) == raw, 'EXACT_CANONICAL_TRANSPORT_REQUIRED')
    result = object.__new__(DecodedProvincialInputBatch)
    values = dict(context=expected_context, entering_snapshot=snapshot, components=components, origins=origins,
                  transport_raw=raw, transport_sha256=expected_sha256, scope=SCOPE, **dict.fromkeys(FALSE_FLAGS, False))
    for k, v in values.items():
        object.__setattr__(result, k, v)
    return result


def select_provincial_origin(batch, origin_index):
    _require(type(batch) is DecodedProvincialInputBatch and batch.scope == SCOPE and all(getattr(batch, f) is False for f in FALSE_FLAGS),
             'EXACT_UNADMITTED_BATCH_REQUIRED')
    _require(type(origin_index) is int and 0 <= origin_index < 31, 'PROVINCIAL_ORIGIN_INDEX_REQUIRED')
    fresh = decode_provincial_input_transport(batch.transport_raw, expected_sha256=batch.transport_sha256, expected_context=batch.context)
    def identity(rows):
        _require(type(rows) is tuple and all(type(row) is ProvincialOriginInput for row in rows), 'EXACT_ORIGIN_VIEWS_REQUIRED')
        result = []
        for row in rows:
            values = (row.r_a, row.r_b, row.transfer_income, row.borrowing_rate_gap, row.net_effective_wage, row.labor_weight)
            _require(type(row.origin) is str and type(row.origin_index) is int
                     and all(type(v) is float and isfinite(v) for v in values), 'EXACT_ORIGIN_VIEW_CONTENT_REQUIRED')
            result.append((row.origin, row.origin_index, tuple(v.hex() for v in values)))
        return tuple(result)
    _require(identity(fresh.origins) == identity(batch.origins) and fresh.entering_snapshot == batch.entering_snapshot
             and fresh.components == batch.components, 'DECODED_BATCH_CONTENT_CHANGED')
    return batch.origins[origin_index]


def prepare_provincial_pending_wage_record(batch, envelope):
    """Connect later-round payloads to the original pending record, without a witness."""
    select_provincial_origin(batch, 0)
    return _pending_wage_record_from_checked_batch(batch, envelope)


def _pending_wage_record_from_checked_batch(batch, envelope):
    """Internal composition after the caller has checked the complete batch."""
    _require(type(envelope) is pre.PendingWageEnvelope, 'EXACT_PENDING_WAGE_ENVELOPE_REQUIRED')
    envelope.__post_init__()
    wc, ctx = envelope.context, batch.context.binding_context
    _require(type(wc) is pre.WageInvocationContext and wc.context_id == ctx.context_id
             and wc.province_order == ctx.province_order and wc.entering_iteration == ctx.entering_iteration
             and wc.source_bundle_sha256 == ctx.source_bundle_sha256
             and wc.source_root_sha256 == batch.context.wage_source_root_sha256, 'PENDING_WAGE_CONTEXT_MISMATCH')
    by_role = {c.role: c for c in batch.components}
    expected = tuple(pre.PayloadIdentity(role, by_role[role].sha256, len(by_role[role].data)) for role in sorted(pre.WAGE_INPUT_ROLES))
    _require(envelope.inputs == expected, 'PENDING_WAGE_INPUT_COMPONENT_MISMATCH')
    return wages.adapt_production_wage_payload(envelope, by_role['net_wage_output'].data, expected_context=wc)
