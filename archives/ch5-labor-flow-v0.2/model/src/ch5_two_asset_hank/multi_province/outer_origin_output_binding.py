"""Same-record supplied output capsules; never an execution or consumption grant.

Targets retain live object identity; files retain exact declared lineage and a
caller-pinned digest. No worker, loader, grid construction or HA call is made.
The checks do not establish scientific provenance or OS-level path isolation.
"""
from dataclasses import dataclass, field
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from types import MappingProxyType
import uuid

from .outer_consumption_snapshot import (
    _binding, _canonical, _validate, decode_consumption_snapshot,
    encode_consumption_snapshot, require_consumption_snapshot_binding,
)
from .outer_ha_blackbox_executor import PreparedOriginExecution, prepare_origin_execution
from .outer_runtime_guards import _ArrayGuard, _no_duplicate_keys, _regular_path, _value

SCHEMA = 'CH5_SAME_RECORD_ORIGIN_OUTPUT_V1'
KIND = 'SUPPLIED_ORIGIN_OUTPUT_NOT_RUNTIME_PROOF'
FALSE_FLAGS = ('consumer_ready', 'runtime_execution_verified', 'scientific_acceptance',
               'formal_ha_accepted', 'model_activation', 'Results', 'REAL_GE')


def _require(ok, code):
    if not ok:
        raise ValueError(code)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _codec_json(value,meter):return _canonical(value) if meter is None else meter.json_bytes(value,label='origin_output_json')
def _codec_parse(raw,meter,hook=None):return json.loads(raw,object_pairs_hook=hook) if meter is None else meter.json_loads(raw,label='origin_output_parse',object_pairs_hook=hook)
def _codec_sha(raw,meter):return _sha(raw) if meter is None else meter.sha256(raw,label='origin_output_digest')
def _codec_scope(meter):return nullcontext() if meter is None else meter.guard()


def _digest(value):
    return type(value) is str and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def _checked_plan(plan):
    _require(type(plan) is PreparedOriginExecution and all(getattr(plan, f) is False for f in
             ('runtime_admitted', 'scientific_acceptance', 'model_activation')),
             'OUTPUT_REQUIRES_UNADMITTED_PREPARATION')
    checked = prepare_origin_execution(plan.binding, plan.request, plan.source_plan)
    _require(type(plan.scope) is str and plan.scope == checked.scope
             and plan.execution_sha256 == checked.execution_sha256,
             'OUTPUT_EXECUTION_PREPARATION_CHANGED')


def _references(plan):
    request, binding = plan.request, plan.binding
    inputs = request.inputs
    return (plan, binding, request, inputs, request.context, binding.record, inputs.wage_record,
            inputs.wages, inputs.labor_weights)


def _values(plan):
    request, inputs = plan.request, plan.request.inputs
    return _value((plan.binding, plan.source_plan, plan.scope, plan.execution_sha256,
        tuple(getattr(request, k) for k in ('origin_index', 'transfer_income', 'borrowing_rate_gap')),
        tuple(getattr(inputs, k) for k in
              ('r_a', 'r_b', 'origin_index', 'expected_context_id', 'expected_province_order'))))


def _directory_identity(root):
    identity = []
    for path in reversed((root, *root.parents)):
        info = os.lstat(path)
        attributes = getattr(info, 'st_file_attributes', None)
        _require(os.name != 'nt' or attributes is not None, 'OUTPUT_REPARSE_STATE_UNKNOWN')
        _require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode)
                 and not (attributes or 0) & 1024, 'OUTPUT_DIRECTORY_REPARSE_OR_TYPE_STOP')
        identity.append((info.st_dev, info.st_ino))
    return tuple(identity)


@dataclass(frozen=True, init=False)
class OriginOutputTarget:
    plan: object
    output_root: Path
    artifact_name: str
    identity_json: bytes
    references: tuple
    values: tuple
    arrays: tuple
    directories: tuple
    consumer_ready: bool = field(default=False, init=False)
    runtime_execution_verified: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    formal_ha_accepted: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)
    Results: bool = field(default=False, init=False)
    REAL_GE: bool = field(default=False, init=False)

    def __init__(self, *_args, **_kwargs):
        raise ValueError('ORIGIN_OUTPUT_TARGET_FACTORY_REQUIRED')


def prepare_origin_output_target(plan, *, output_root, artifact_name, expected_execution_sha256,
        retained_identity_raw=None,expected_identity_sha256=None):
    """Bind a pending same-record target; existing root required, create nothing."""
    _checked_plan(plan)
    _require(_digest(expected_execution_sha256) and expected_execution_sha256 == plan.execution_sha256,
             'OUTPUT_EXTERNAL_EXECUTION_PIN_MISMATCH')
    root = Path(output_root)
    _require(root.is_absolute() and '..' not in root.parts and str(root) == os.path.abspath(root),
             'OUTPUT_EXPLICIT_ABSOLUTE_ROOT_REQUIRED')
    _require(type(artifact_name) is str and re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]*\.json', artifact_name)
             and artifact_name.split('.')[0].upper() not in
             {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))},
             'OUTPUT_SINGLE_REGULAR_JSON_NAME_REQUIRED')
    directories = _directory_identity(root)
    if os.path.lexists(root/artifact_name):
        raise FileExistsError('OUTPUT_TARGET_ALREADY_EXISTS')
    _require((retained_identity_raw is None)==(expected_identity_sha256 is None),
        'RETAINED_OUTPUT_IDENTITY_AND_EXTERNAL_PIN_REQUIRED_TOGETHER')
    if retained_identity_raw is None:
        target_id=uuid.uuid4().hex
    else:
        _require(type(retained_identity_raw) is bytes and 0<len(retained_identity_raw)<=16384
            and _digest(expected_identity_sha256) and _sha(retained_identity_raw)==expected_identity_sha256,
            'RETAINED_OUTPUT_IDENTITY_PIN_CHANGED')
        saved=json.loads(retained_identity_raw,object_pairs_hook=_no_duplicate_keys)
        _require(type(saved) is dict and type(saved.get('target_id')) is str
            and re.fullmatch('[0-9a-f]{32}',saved['target_id']) is not None,'RETAINED_OUTPUT_TARGET_ID_REQUIRED')
        target_id=saved['target_id']
    binding = plan.binding
    identity = _canonical(dict(schema=SCHEMA, target_id=target_id,
        execution_sha256=expected_execution_sha256,
        pending_binding_sha256=binding.binding_sha256, source_plan_sha256=_sha(plan.source_plan),
        consumer_manifest_sha256=_sha(binding.consumer_manifest),
        wage_observation_sha256=binding.record.saved_observation.receipt_sha256,
        wage_output_sha256=_sha(binding.record.output_bytes),
        origin_binding=_binding(plan.request, binding.context.grid_sha256),
        output_root_sha256=_sha(os.fsencode(root)), artifact_name=artifact_name))
    _require(retained_identity_raw is None or identity==retained_identity_raw,'RETAINED_OUTPUT_IDENTITY_BINDING_CHANGED')
    target = object.__new__(OriginOutputTarget)
    values = dict(plan=plan, output_root=root, artifact_name=artifact_name, identity_json=identity,
        references=_references(plan), values=_values(plan),
        arrays=tuple(_ArrayGuard.capture(a) for a in (plan.request.inputs.wages, plan.request.inputs.labor_weights)),
        directories=directories, **dict.fromkeys(FALSE_FLAGS, False))
    for key, value in values.items():
        object.__setattr__(target, key, value)
    return target


def _check_target(target):
    _require(type(target) is OriginOutputTarget and all(getattr(target, f) is False for f in FALSE_FLAGS),
             'OUTPUT_TARGET_CANNOT_GRANT_QUALIFICATION')
    references = _references(target.plan)
    _require(all(a is b for a, b in zip(references, target.references)), 'OUTPUT_SAME_RECORD_OBJECT_CHANGED')
    for guard, array in zip(target.arrays, references[-2:]):
        guard.check(array)
    _require(_values(target.plan) == target.values, 'OUTPUT_SAME_RECORD_VALUES_CHANGED')
    _checked_plan(target.plan)
    _require(_directory_identity(target.output_root) == target.directories, 'OUTPUT_DIRECTORY_IDENTITY_CHANGED')
    identity = json.loads(target.identity_json)
    _require(identity['output_root_sha256'] == _sha(os.fsencode(target.output_root))
             and identity['artifact_name'] == target.artifact_name, 'OUTPUT_PATH_BINDING_CHANGED')


def _reply_values(target, reply, np,byte_meter=None):
    # Only a supplied-reply operation needs the native container dependency.
    from .outer_ha_batch_adapter import OriginHouseholdReply, UNSCALED_STATS, _scalar
    request = target.plan.request
    _require(type(reply) is OriginHouseholdReply and reply.request is request
             and reply.initializer_inputs is request.inputs and reply.hjb_inputs is request.inputs,
             'OUTPUT_REPLY_SAME_REQUEST_INPUTS_REQUIRED')
    _require(type(reply.post_grid_sha256) is str and reply.post_grid_sha256 == request.context.grid_sha256
             and type(reply.units) is str and reply.units == UNSCALED_STATS and reply.converged is True,
             'OUTPUT_REPLY_GRID_UNITS_OR_CONVERGENCE_CHANGED')
    require_consumption_snapshot_binding(reply.consumption_snapshot, request, request.context.grid_sha256,byte_meter=byte_meter)
    _validate(reply.consumption_snapshot, np,byte_meter)
    return dict(**{k: _scalar(getattr(reply, k)) for k in ('ct', 'household_lt', 'at', 'bt', 'at_tax')},
                converged=True, units=reply.units, post_grid_sha256=reply.post_grid_sha256)


@dataclass(frozen=True)
class BoundOriginOutput:
    target: OriginOutputTarget
    artifact_sha256: str
    consumption_snapshot: object
    reply_values: object
    consumer_ready: bool = field(default=False, init=False)
    runtime_execution_verified: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    formal_ha_accepted: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)
    Results: bool = field(default=False, init=False)
    REAL_GE: bool = field(default=False, init=False)


def encode_bound_origin_output(target, reply, *, np,byte_meter=None):
    """Encode the existing supplied capsule format without creating a file."""
    with _codec_scope(byte_meter):return _encode_output(target,reply,np,byte_meter)


def _encode_output(target,reply,np,byte_meter):
    _check_target(target)
    values = _reply_values(target, reply, np,byte_meter)
    body = dict(schema=SCHEMA, kind=KIND, target=_codec_parse(target.identity_json,byte_meter), reply=values,
        snapshot=_codec_parse(encode_consumption_snapshot(reply.consumption_snapshot, np=np,byte_meter=byte_meter),byte_meter),
        **dict.fromkeys(FALSE_FLAGS, False))
    raw = _codec_json(dict(body, payload_sha256=_codec_sha(_codec_json(body,byte_meter),byte_meter)),byte_meter) + b'\n'
    _check_target(target)
    return raw


def save_bound_origin_output(target, reply, *, np,byte_meter=None):
    """Save one supplied capsule exclusively; a failed/partial file is retained."""
    raw = encode_bound_origin_output(target, reply, np=np,byte_meter=byte_meter)
    with (target.output_root/target.artifact_name).open('xb') as stream:
        _require(stream.write(raw) == len(raw), 'OUTPUT_INCOMPLETE_WRITE_RETAINED')
    return load_bound_origin_output(target, expected_artifact_sha256=_codec_sha(raw,byte_meter), np=np,byte_meter=byte_meter)


def load_bound_origin_output(target, *, expected_artifact_sha256, np,byte_meter=None,output_budget=None):
    """Check external digest, same-record target and C/g before returning supplied data."""
    with _codec_scope(byte_meter):return _load_output(target,expected_artifact_sha256,np,byte_meter,output_budget)


def _load_output(target,expected_artifact_sha256,np,byte_meter,output_budget=None):
    _check_target(target)
    _require(_digest(expected_artifact_sha256), 'OUTPUT_EXTERNAL_ARTIFACT_PIN_REQUIRED')
    path = target.output_root/target.artifact_name
    before = _regular_path(path)
    if output_budget is None:raw=path.read_bytes()
    else:
        from .outer_first_return_output_budget import require_origin_output_budget
        require_origin_output_budget(output_budget,target)
        raw=output_budget.read('origin')
    after = _regular_path(path)
    stamp = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    _require(stamp(before) == stamp(after), 'OUTPUT_FILE_CHANGED_DURING_READ')
    _require(_codec_sha(raw,byte_meter) == expected_artifact_sha256, 'OUTPUT_EXTERNAL_ARTIFACT_DIGEST_MISMATCH')
    payload = _codec_parse(raw,byte_meter,_no_duplicate_keys)
    _require(type(payload) is dict and set(payload) ==
             {'schema', 'kind', 'target', 'reply', 'snapshot', 'payload_sha256', *FALSE_FLAGS}
             and payload['schema'] == SCHEMA and payload['kind'] == KIND
             and all(payload[f] is False for f in FALSE_FLAGS), 'OUTPUT_EXACT_UNQUALIFIED_CAPSULE_REQUIRED')
    body = {k:v for k, v in payload.items() if k != 'payload_sha256'}
    _require(_codec_sha(_codec_json(body,byte_meter),byte_meter) == payload['payload_sha256'], 'OUTPUT_PAYLOAD_DIGEST_MISMATCH')
    _require(_codec_json(payload['target'],byte_meter) == target.identity_json, 'OUTPUT_TARGET_BINDING_MISMATCH')
    snapshot = decode_consumption_snapshot(_codec_json(payload['snapshot'],byte_meter), target.plan.request, np=np,byte_meter=byte_meter)
    from .outer_ha_batch_adapter import OriginHouseholdReply
    request = target.plan.request
    values = payload['reply']
    _require(type(values) is dict and set(values) ==
             {'ct', 'household_lt', 'at', 'bt', 'at_tax', 'converged', 'units', 'post_grid_sha256'},
             'OUTPUT_EXACT_REPLY_FIELDS_REQUIRED')
    reply = OriginHouseholdReply(request, request.inputs, request.inputs,
        consumption_snapshot=snapshot, **values)
    checked = _reply_values(target, reply, np,byte_meter)
    _check_target(target)
    return BoundOriginOutput(target, expected_artifact_sha256, snapshot, MappingProxyType(checked))
