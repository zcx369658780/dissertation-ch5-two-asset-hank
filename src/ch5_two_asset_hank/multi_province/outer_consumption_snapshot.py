"""Save raw household C and original g outside the immutable HA calculation.

NumPy is supplied explicitly by the caller. Importing this module neither loads
numerical dependencies nor opens a consumer gate. Persisted data is not proof
of an HA run, source qualification, grid generation or scientific acceptance.
"""
from dataclasses import dataclass, field
from contextlib import nullcontext
import base64
import hashlib
import json
from math import isfinite, prod
from numbers import Real
from pathlib import Path

SCHEMA = 'CH5_RAW_CONSUMPTION_DENSITY_SNAPSHOT_V1'
KIND = 'RAW_POLICY_C_AND_ORIGINAL_KFE_DENSITY'


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _canonical(value,byte_meter=None):
    if byte_meter is not None:return byte_meter.json_bytes(value,label='snapshot_json')
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def _json(raw,byte_meter=None,hook=None):
    return json.loads(raw,object_pairs_hook=hook) if byte_meter is None else byte_meter.json_loads(raw,label='snapshot_parse',object_pairs_hook=hook)


def _sha(raw,byte_meter=None):
    return hashlib.sha256(raw).hexdigest() if byte_meter is None else byte_meter.sha256(raw,label='snapshot_digest')


def _scope(byte_meter):return nullcontext() if byte_meter is None else byte_meter.guard()


def _binding(request, grid_sha256):
    context, index = request.context, request.origin_index
    _require(type(index) is int and 0 <= index < len(context.province_order),
             'SNAPSHOT_ORIGIN_REQUIRED')
    _require(type(grid_sha256) is str and len(grid_sha256) == 64
             and grid_sha256 == context.grid_sha256, 'SNAPSHOT_GRID_BINDING_MISMATCH')
    return dict(context_id=context.context_id, province_order=list(context.province_order),
                origin_index=index, entering_iteration=context.entering_iteration,
                snapshot_sha256=context.snapshot_sha256,
                source_bundle_sha256=context.source_bundle_sha256, grid_sha256=grid_sha256)


def _array(array, np):
    _require(type(array) is np.ndarray and array.ndim == 3
             and all(n > 0 for n in array.shape)
             and array.dtype.kind == 'f' and array.dtype.itemsize in (4, 8)
             and bool(np.isfinite(array).all()), 'FINITE_RAW_3D_FLOAT_ARRAY_REQUIRED')
    return array


def _immutable_copy(array, np,byte_meter=None):
    raw=array.tobytes(order='C') if byte_meter is None else byte_meter.copy_buffer(array,order='C',label='snapshot_immutable_copy')
    return np.frombuffer(raw, dtype=array.dtype).reshape(array.shape)


def _layout(array):
    return dict(strides=list(array.strides), writeable=bool(array.flags.writeable),
                c_contiguous=bool(array.flags.c_contiguous),
                f_contiguous=bool(array.flags.f_contiguous))


def _encoded_array(array,byte_meter=None):
    raw=array.tobytes(order='C') if byte_meter is None else byte_meter.copy_buffer(array,order='C',label='snapshot_encode_array')
    text=base64.b64encode(raw).decode('ascii') if byte_meter is None else byte_meter.base64_encode(raw,label='snapshot_base64')
    return dict(dtype=array.dtype.str, shape=list(array.shape),
                data_base64=text)


@dataclass(frozen=True)
class ConsumptionSnapshot:
    request: object
    inputs: object
    consumption: object
    density: object
    cell_weight: float
    grid_sha256: str
    binding_json: bytes
    source_layout_json: bytes
    snapshot_sha256: str
    consumer_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    formal_ha_accepted: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)
    Results: bool = field(default=False, init=False)
    REAL_GE: bool = field(default=False, init=False)


def _payload(snapshot,byte_meter=None):
    return dict(schema=SCHEMA, kind=KIND, binding=_json(snapshot.binding_json,byte_meter),
                source_layout=_json(snapshot.source_layout_json,byte_meter),
                cell_weight=snapshot.cell_weight,
                consumption=_encoded_array(snapshot.consumption,byte_meter),
                density=_encoded_array(snapshot.density,byte_meter))


def require_consumption_snapshot_binding(snapshot, request, grid_sha256,*,byte_meter=None):
    """Check a declared same-request companion; this does not admit runtime use."""
    _require(type(snapshot) is ConsumptionSnapshot, 'EXACT_CONSUMPTION_SNAPSHOT_REQUIRED')
    _require(snapshot.request is request and snapshot.inputs is request.inputs
             and snapshot.grid_sha256 == grid_sha256
             and snapshot.binding_json == _canonical(_binding(request, grid_sha256),byte_meter),
             'SNAPSHOT_REQUEST_OR_INPUT_CHANGED')
    _require(not isinstance(snapshot.cell_weight, bool)
             and isinstance(snapshot.cell_weight, Real)
             and isfinite(float(snapshot.cell_weight)) and snapshot.cell_weight > 0,
             'ORIGINAL_POSITIVE_CELL_WEIGHT_REQUIRED')
    _require(_sha(_canonical(_payload(snapshot,byte_meter),byte_meter),byte_meter) == snapshot.snapshot_sha256,
             'CONSUMPTION_SNAPSHOT_DIGEST_MISMATCH')
    _require(all(getattr(snapshot, flag) is False for flag in (
        'consumer_ready', 'scientific_acceptance', 'formal_ha_accepted',
        'model_activation', 'Results', 'REAL_GE')), 'SNAPSHOT_CANNOT_GRANT_QUALIFICATION')


def _validate(snapshot, np,byte_meter=None):
    require_consumption_snapshot_binding(snapshot, snapshot.request, snapshot.grid_sha256,byte_meter=byte_meter)
    c, g = _array(snapshot.consumption, np), _array(snapshot.density, np)
    _require(c.shape == g.shape and not c.flags.writeable and not g.flags.writeable,
             'READONLY_MATCHED_C_G_REQUIRED')


def capture_consumption_snapshot(request, consumption, density, cell_weight, grid_sha256, *, np,byte_meter=None):
    """Copy existing returned arrays; do not solve, weight C, normalize g or mutate sources."""
    with _scope(byte_meter):return _capture(request,consumption,density,cell_weight,grid_sha256,np,byte_meter)


def _capture(request,consumption,density,cell_weight,grid_sha256,np,byte_meter):
    c, g = _array(consumption, np), _array(density, np)
    _require(c.shape == g.shape, 'CONSUMPTION_DENSITY_SHAPE_MISMATCH')
    _require(not isinstance(cell_weight, bool) and isinstance(cell_weight, Real)
             and isfinite(float(cell_weight)) and cell_weight > 0,
             'ORIGINAL_POSITIVE_CELL_WEIGHT_REQUIRED')
    binding = _canonical(_binding(request, grid_sha256),byte_meter)
    layout = _canonical(dict(consumption=_layout(c), density=_layout(g)),byte_meter)
    snapshot = ConsumptionSnapshot(
        request, request.inputs, _immutable_copy(c, np,byte_meter), _immutable_copy(g, np,byte_meter),
        float(cell_weight), grid_sha256, binding, layout, '')
    object.__setattr__(snapshot, 'snapshot_sha256',
                       _sha(_canonical(_payload(snapshot,byte_meter),byte_meter),byte_meter))
    _validate(snapshot, np,byte_meter)
    return snapshot


def encode_consumption_snapshot(snapshot, *, np,byte_meter=None):
    """Return the existing data format without creating a file or granting use."""
    with _scope(byte_meter):
        _validate(snapshot, np,byte_meter)
        payload = dict(_payload(snapshot,byte_meter), snapshot_sha256=snapshot.snapshot_sha256)
        return _canonical(payload,byte_meter) + b'\n'


def save_consumption_snapshot(snapshot, path, *, np,byte_meter=None):
    """Write one new private artifact; the existing parent directory must already exist."""
    raw = encode_consumption_snapshot(snapshot, np=np,byte_meter=byte_meter)
    with Path(path).open('xb') as stream:
        stream.write(raw)


def _decode_array(raw, np,byte_meter=None):
    _require(type(raw) is dict and set(raw) == {'dtype', 'shape', 'data_base64'},
             'EXACT_ARRAY_PAYLOAD_REQUIRED')
    shape = raw['shape']
    _require(type(shape) is list and len(shape) == 3
             and all(type(n) is int and n > 0 for n in shape), 'EXACT_3D_SHAPE_REQUIRED')
    dtype = np.dtype(raw['dtype'])
    _require(dtype.kind == 'f' and dtype.itemsize in (4, 8), 'RAW_FLOAT_DTYPE_REQUIRED')
    try:
        data = base64.b64decode(raw['data_base64'], validate=True) if byte_meter is None else byte_meter.base64_decode(raw['data_base64'],expected_size=prod(shape)*dtype.itemsize,label='snapshot_decode_array')
    except (TypeError, ValueError) as exc:
        raise ValueError('VALID_ARRAY_BYTES_REQUIRED') from exc
    _require(len(data) == prod(shape)*dtype.itemsize, 'ARRAY_BYTE_COUNT_MISMATCH')
    return np.frombuffer(data, dtype=dtype).reshape(shape)


def decode_consumption_snapshot(raw, request, *, np,byte_meter=None):
    """Decode the existing data format against an explicit request, without granting use."""
    with _scope(byte_meter):return _decode(raw,request,np,byte_meter)


def _decode(raw,request,np,byte_meter):
    _require(type(raw) is bytes, 'SNAPSHOT_BYTES_REQUIRED')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            _require(key not in result, 'DUPLICATE_SNAPSHOT_FIELD')
            result[key] = value
        return result

    payload = _json(raw,byte_meter,unique)
    _require(type(payload) is dict and set(payload) == {
        'schema', 'kind', 'binding', 'source_layout', 'cell_weight',
        'consumption', 'density', 'snapshot_sha256'}, 'EXACT_SNAPSHOT_PAYLOAD_REQUIRED')
    _require(payload['schema'] == SCHEMA and payload['kind'] == KIND,
             'RAW_CONSUMPTION_KIND_REQUIRED')
    digest = payload['snapshot_sha256']
    body = {k: v for k, v in payload.items() if k != 'snapshot_sha256'}
    _require(_sha(_canonical(body,byte_meter),byte_meter) == digest,
             'CONSUMPTION_SNAPSHOT_DIGEST_MISMATCH')
    binding = payload['binding']
    _require(type(binding) is dict and 'grid_sha256' in binding
             and binding == _binding(request, binding['grid_sha256']),
             'PERSISTED_REQUEST_BINDING_MISMATCH')
    c, g = _decode_array(payload['consumption'], np,byte_meter), _decode_array(payload['density'], np,byte_meter)
    snapshot = ConsumptionSnapshot(request, request.inputs, c, g, payload['cell_weight'],
        binding['grid_sha256'], _canonical(binding,byte_meter), _canonical(payload['source_layout'],byte_meter), digest)
    _require(not isinstance(snapshot.cell_weight, bool)
             and isinstance(snapshot.cell_weight, Real)
             and isfinite(float(snapshot.cell_weight)) and snapshot.cell_weight > 0,
             'ORIGINAL_POSITIVE_CELL_WEIGHT_REQUIRED')
    _validate(snapshot, np,byte_meter)
    return snapshot


def load_consumption_snapshot(path, request, *, np,byte_meter=None):
    """Read a data companion bound to an explicit request, without granting provenance or use."""
    return decode_consumption_snapshot(Path(path).read_bytes(), request, np=np,byte_meter=byte_meter)
