"""Original native data types for supplied provincial candidates; never run HA.

All module imports are original definitions. Only frozen data construction and
the existing household-request factory are used. No solver/backend, permission,
process, attempt or old A witness is constructed.
"""
from dataclasses import asdict, dataclass, field, fields
import base64
from io import BytesIO
from math import isfinite

import numpy as np

from ..contracts import EconomicParams
from ..matlab_faithful_hjb import MatlabFaithfulHJBGrid, MatlabFaithfulHJBNumerics
from . import outer_ha_batch_adapter as adapter
from . import outer_provincial_input_transport as wire
from .temp31_ha_taxfree_bootstrap import (
    SUPPLIED_INITIAL_NET_WAGE_GUESS, Temp31EffectiveWageRecord, supplied_initial_net_wage_record,
)

GRID_COMPONENT_SCHEMA = 'CH5_SAVED_GRID_FILE_COMPONENT_V1'
GRID_SHAPES = (('a', (20,)), ('b', (20,)), ('switch_matrix', (2, 2)), ('z', (2,)))
SCOPE = 'ORIGINAL_NATIVE_DATA_REQUEST_PREPARATION_NOT_PROTECTED_WORKER_OR_RUN'
_require, _sha, _json, _canonical = wire._require, wire._sha, wire._json, wire._canonical


def encode_saved_grid_component(array_files):
    """Pack caller-supplied saved .npy bytes only; no array generation or I/O."""
    _require(type(array_files) is tuple and tuple(r[0] for r in array_files) == tuple(k for k, _ in GRID_SHAPES),
             'ORDERED_FOUR_SAVED_GRID_FILES_REQUIRED')
    rows = []
    for role, raw in array_files:
        wire._bytes(raw)
        rows.append(dict(role=role, byte_count=len(raw), sha256=_sha(raw), data_b64=base64.b64encode(raw).decode('ascii')))
    raw = _canonical(dict(schema=GRID_COMPONENT_SCHEMA, arrays=rows))
    return wire._bytes(raw)


def _grid_identity(grid):
    # Same shape/dtype/tobytes(order='A') identity as the frozen original helper.
    return _sha(_canonical({k: dict(shape=tuple(getattr(grid, k).shape), dtype=getattr(grid, k).dtype.str,
        sha256=_sha(getattr(grid, k).tobytes(order='A'))) for k in ('b', 'a', 'z', 'switch_matrix')}))


def _grid(raw, expected_sha256):
    d = _json(raw)
    _require(type(d) is dict and set(d) == {'schema', 'arrays'} and d['schema'] == GRID_COMPONENT_SCHEMA
             and type(d['arrays']) is list and len(d['arrays']) == 4, 'SAVED_GRID_COMPONENT_REQUIRED')
    arrays = {}
    for (role, expected_shape), row in zip(GRID_SHAPES, d['arrays']):
        _require(type(row) is dict and set(row) == {'role', 'byte_count', 'sha256', 'data_b64'}
                 and row['role'] == role, 'GRID_FILE_ROLE_OR_FIELDS_MISMATCH')
        file_raw = wire._unbase64(row['data_b64'], row['byte_count'])
        _require(_sha(file_raw) == wire._digest(row['sha256']), 'GRID_FILE_PIN_MISMATCH')
        # Check the small frozen shape before np.load can allocate a forged size.
        buffer = BytesIO(file_raw)
        try:
            version = np.lib.format.read_magic(buffer)
            _require(version in ((1, 0), (2, 0)), 'SUPPORTED_NPY_VERSION_REQUIRED')
            reader = np.lib.format.read_array_header_1_0 if version == (1, 0) else np.lib.format.read_array_header_2_0
            shape, fortran, dtype = reader(buffer)
            _require(shape == expected_shape and dtype.str == '<f8' and not dtype.hasobject and fortran is False,
                     'EXACT_FROZEN_GRID_FILE_HEADER_REQUIRED')
            _require(len(file_raw) == buffer.tell() + dtype.itemsize * int(np.prod(shape)), 'GRID_FILE_PAYLOAD_LENGTH_MISMATCH')
            array = np.load(BytesIO(file_raw), allow_pickle=False)
        except (EOFError, OSError, TypeError) as error:
            raise ValueError('INVALID_SAVED_GRID_FILE') from error
        _require(type(array) is np.ndarray and bool(np.isfinite(array).all()), 'FINITE_SAVED_GRID_ARRAY_REQUIRED')
        arrays[role] = array
    grid = MatlabFaithfulHJBGrid(**arrays)
    _require(_grid_identity(grid) == wire._digest(expected_sha256), 'FROZEN_GRID_IDENTITY_MISMATCH')
    return grid


def _settings(raw, expected_file_sha256, cls):
    _require(_sha(raw) == wire._digest(expected_file_sha256), 'FROZEN_SETTINGS_FILE_PIN_MISMATCH')
    d = _json(raw)
    _require(type(d) is dict and set(d) == {'values', 'float_hex', 'canonical_sha256', 'class_source'}, 'FROZEN_SETTINGS_RECORD_REQUIRED')
    names = {f.name for f in fields(cls)}
    _require(type(d['values']) is dict and set(d['values']) == names and type(d['float_hex']) is dict,
             'EXACT_ORIGINAL_SETTINGS_FIELDS_REQUIRED')
    expected_hex = {}
    for k, value in d['values'].items():
        if cls is MatlabFaithfulHJBNumerics and k == 'max_iterations':
            _require(type(value) is int and value > 0, 'ORIGINAL_ITERATION_COUNT_REQUIRED')
        else:
            _require(type(value) is float and isfinite(value), 'ORIGINAL_FINITE_FLOAT_SETTING_REQUIRED')
            expected_hex[k] = value.hex()
    _require(d['float_hex'] == expected_hex and _sha(_canonical(d['values'])) == d['canonical_sha256'],
             'FROZEN_SETTINGS_BIT_IDENTITY_MISMATCH')
    return cls(**d['values'])


def _layout(array):
    return (tuple(array.shape), array.dtype.str, tuple(array.strides),
            bool(array.flags.writeable), bool(array.flags.c_contiguous), bool(array.flags.f_contiguous))


@dataclass(frozen=True, init=False)
class PreparedProvincialRequestBundle:
    candidate_batch: wire.DecodedProvincialInputBatch
    household_batch: adapter.PreparedHouseholdBatch
    grid: MatlabFaithfulHJBGrid
    params: EconomicParams
    numerics: MatlabFaithfulHJBNumerics
    expected_parameters_sha256: str
    expected_controls_sha256: str
    _grid_arrays: tuple
    _grid_layouts: tuple
    _requests: tuple
    _input_objects: tuple
    _wage_record: object
    _wage_envelope_sha256: str | None
    _original_roots: tuple
    scope: str = field(default=SCOPE, init=False)
    runtime_admitted: bool = field(default=False, init=False)
    consumer_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)

    def __init__(self, *_args, **_kwargs):
        raise ValueError('PROVINCIAL_REQUEST_BUNDLE_FACTORY_REQUIRED')


def prepare_provincial_request_bundle(batch, envelope=None, *, expected_parameters_sha256, expected_controls_sha256):
    """Build original grid/settings/request containers, without any HA entry."""
    wire.select_provincial_origin(batch, 0)
    return _assemble_checked_provincial_requests(batch, envelope,
        expected_parameters_sha256=expected_parameters_sha256, expected_controls_sha256=expected_controls_sha256)


def _initial_wage_record(batch, components):
    return supplied_initial_net_wage_record(
        context_id=batch.context.binding_context.context_id,
        province_order=batch.context.binding_context.province_order,
        net_wages_by_origin=_json(components['net_wage_output']),
        tax_by_destination=_json(components['destination_taxes']),
        sigma_destination_origin=_json(components['sigma_destination_origin']))


def _assemble_checked_provincial_requests(batch, envelope, *, expected_parameters_sha256, expected_controls_sha256):
    """One assembly after a full input check; do not decode the same packet again."""
    components = {c.role: c.data for c in batch.components}
    grid = _grid(components['grid_artifact'], batch.context.binding_context.grid_sha256)
    params = _settings(components['economic_parameters'], expected_parameters_sha256, EconomicParams)
    numerics = _settings(components['numerical_controls'], expected_controls_sha256, MatlabFaithfulHJBNumerics)
    if batch.context.binding_context.entering_iteration == 1:
        _require(envelope is None, 'INITIAL_GUESS_HAS_NO_PRODUCER_ENVELOPE')
        record = _initial_wage_record(batch, components)
        envelope_sha256 = None
    else:
        record = wire._pending_wage_record_from_checked_batch(batch, envelope)
        envelope_sha256 = _sha(_canonical(asdict(record.envelope)))
    prepared = adapter.prepare_household_batch(batch.context.binding_context, batch.entering_snapshot, record)
    names = ('b', 'a', 'z', 'switch_matrix')
    arrays = tuple(getattr(grid, k) for k in names)
    result = object.__new__(PreparedProvincialRequestBundle)
    values = dict(candidate_batch=batch, household_batch=prepared, grid=grid, params=params, numerics=numerics,
        expected_parameters_sha256=expected_parameters_sha256, expected_controls_sha256=expected_controls_sha256,
        _grid_arrays=arrays, _grid_layouts=tuple(_layout(a) for a in arrays),
        _requests=prepared.requests, _input_objects=tuple(r.inputs for r in prepared.requests),
        _wage_record=record, _wage_envelope_sha256=envelope_sha256,
        _original_roots=(prepared, grid, params, numerics), scope=SCOPE,
        runtime_admitted=False, consumer_ready=False, scientific_acceptance=False, model_activation=False)
    for k, v in values.items():
        object.__setattr__(result, k, v)
    _validate_native_request_bundle(result)
    return result


def validate_provincial_request_bundle(bundle):
    """Full boundary validation; ordinary batch iteration need not repeat it."""
    _require(type(bundle) is PreparedProvincialRequestBundle and bundle.scope == SCOPE
             and all(getattr(bundle, k) is False for k in ('runtime_admitted', 'consumer_ready', 'scientific_acceptance', 'model_activation')),
             'UNADMITTED_ORIGINAL_REQUEST_BUNDLE_REQUIRED')
    batch, prepared = bundle.candidate_batch, bundle.household_batch
    _require(type(bundle._original_roots) is tuple and len(bundle._original_roots) == 4
             and all(a is b for a, b in zip((prepared, bundle.grid, bundle.params, bundle.numerics), bundle._original_roots)),
             'ORIGINAL_NATIVE_ROOT_OBJECT_CHANGED')
    wire.select_provincial_origin(batch, 0)
    return _validate_native_request_bundle(bundle)


def _validate_native_request_bundle(bundle):
    _require(type(bundle) is PreparedProvincialRequestBundle and bundle.scope == SCOPE
             and all(getattr(bundle, k) is False for k in ('runtime_admitted', 'consumer_ready', 'scientific_acceptance', 'model_activation')),
             'UNADMITTED_ORIGINAL_REQUEST_BUNDLE_REQUIRED')
    batch, prepared = bundle.candidate_batch, bundle.household_batch
    _require(type(bundle._original_roots) is tuple and len(bundle._original_roots) == 4
             and all(a is b for a, b in zip((prepared, bundle.grid, bundle.params, bundle.numerics), bundle._original_roots)),
             'ORIGINAL_NATIVE_ROOT_OBJECT_CHANGED')
    _require(type(prepared) is adapter.PreparedHouseholdBatch and prepared.context is batch.context.binding_context
             and prepared.entering_snapshot == batch.entering_snapshot, 'ORIGINAL_REQUEST_BATCH_CONTEXT_CHANGED')
    adapter._validate_prepared(prepared)
    components = {c.role: c.data for c in batch.components}
    record = prepared.wage_record
    _require(record is bundle._wage_record, 'ORIGINAL_WAGE_RECORD_OBJECT_CHANGED')
    if batch.context.binding_context.entering_iteration == 1:
        _require(type(record) is Temp31EffectiveWageRecord
                 and record.semantics == SUPPLIED_INITIAL_NET_WAGE_GUESS
                 and bundle._wage_envelope_sha256 is None
                 and _canonical(asdict(record)) == _canonical(asdict(_initial_wage_record(batch, components))),
                 'SUPPLIED_INITIAL_WAGE_RECORD_CHANGED')
    else:
        _require(_sha(_canonical(asdict(record.envelope))) == bundle._wage_envelope_sha256
                 and record.output_bytes == components['net_wage_output']
                 and record.saved_observation is None, 'PENDING_PROVINCIAL_WAGE_RECORD_CHANGED')
    _require(type(bundle.grid) is MatlabFaithfulHJBGrid and type(bundle.params) is EconomicParams
             and type(bundle.numerics) is MatlabFaithfulHJBNumerics, 'ORIGINAL_NATIVE_DATA_TYPES_REQUIRED')
    arrays = tuple(getattr(bundle.grid, k) for k in ('b', 'a', 'z', 'switch_matrix'))
    _require(len(bundle._grid_arrays) == 4 and all(a is b for a, b in zip(arrays, bundle._grid_arrays))
             and tuple(_layout(a) for a in arrays) == bundle._grid_layouts
             and _grid_identity(bundle.grid) == batch.context.binding_context.grid_sha256, 'ORIGINAL_GRID_OBJECT_OR_CONTENT_CHANGED')
    for obj, role, pin in ((bundle.params, 'economic_parameters', bundle.expected_parameters_sha256),
                           (bundle.numerics, 'numerical_controls', bundle.expected_controls_sha256)):
        _require(_sha(components[role]) == pin and _canonical(asdict(obj)) == _canonical(_json(components[role])['values']),
                 'ORIGINAL_SETTINGS_OBJECT_CHANGED')
    _require(len(bundle._requests) == len(bundle._input_objects) == 31, 'COMPLETE_ORIGINAL_REQUEST_OBJECTS_REQUIRED')
    for index, (view, request) in enumerate(zip(batch.origins, prepared.requests)):
        _require(type(request) is adapter.OriginHouseholdRequest and request.context is prepared.context
                 and request is bundle._requests[index] and request.inputs is bundle._input_objects[index]
                 and request.inputs.wage_record is prepared.wage_record, 'ORIGINAL_REQUEST_OBJECT_BINDING_CHANGED')
        actual = (request.inputs.r_a, request.inputs.r_b, request.transfer_income, request.borrowing_rate_gap,
                  float(request.inputs.wages[0]), float(request.inputs.labor_weights[0]))
        expected = (view.r_a, view.r_b, view.transfer_income, view.borrowing_rate_gap, view.net_effective_wage, view.labor_weight)
        _require(all(type(v) is float for v in actual) and tuple(v.hex() for v in actual) == tuple(v.hex() for v in expected),
                 'ORIGINAL_REQUEST_SCALAR_BITS_CHANGED')
    return tuple(prepared.requests)


def select_provincial_request(bundle, origin_index):
    _require(type(origin_index) is int and 0 <= origin_index < 31, 'PROVINCIAL_ORIGIN_INDEX_REQUIRED')
    return validate_provincial_request_bundle(bundle)[origin_index]


def prepare_provincial_worker_inputs(transport_raw, *, expected_transport_sha256, expected_context,
                                    envelope=None, expected_parameters_sha256, expected_controls_sha256):
    """One engineering entry: verify bytes once, then assemble original inputs.

    The returned ``household_batch.requests`` tuple can be used as a batch;
    callers need not repeat full validation for each ordinary lookup. A new
    process/trust boundary still uses ``validate_provincial_request_bundle``.
    This function does not launch a worker or issue scientific run authority.
    """
    batch = wire.decode_provincial_input_transport(transport_raw,
        expected_sha256=expected_transport_sha256, expected_context=expected_context)
    return _assemble_checked_provincial_requests(batch, envelope,
        expected_parameters_sha256=expected_parameters_sha256, expected_controls_sha256=expected_controls_sha256)
