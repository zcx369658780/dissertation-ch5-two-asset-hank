"""Supplied A/0 request transport; preserves bytes, never grants HA use.

The original input packet remains opaque. This codec reconstructs an already
prepared request using existing metadata factories; it does not interpret that
packet, recompute wages/taxes, choose parameters or build a scientific grid.
"""
import base64
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field
from math import isfinite
import re

from . import outer_ha_blackbox_executor as executor
from . import outer_production_wage_bridge as wages
from . import outer_saved_wage_observation as obs
from . import temp31_wage_evidence_preflight as pre
from . import temp31_binding_skeleton as contexts
from . import outer_worker_startup_contract as startup
from . import outer_artifact_byte_meter as accounting

SCHEMA='CH5_SUPPLIED_WORKER_INPUT_TRANSPORT_V1'
SCOPE='PREPARED_REQUEST_TRANSPORT_NOT_ACTUAL_INPUT_OR_RUNTIME_QUALIFICATION'
SCALARS=('r_a','r_b','transfer_income','borrowing_rate_gap')
FLAGS=startup.counters.FALSE_FLAGS
FIELDS={'schema','scope','origin_index','binding_context','wage_context','wage_artifacts',
    'original_packet_b64','original_packet_sha256','entering_snapshot_b64','source_plan_b64',
    'scalars','arrays','binding_sha256','execution_sha256','wage_observation_sha256','payload_sha256',*FLAGS}
_require=startup._require
def _scope(byte_meter):
    _require(byte_meter is None or type(byte_meter) is accounting.ArtifactByteMeter,'EXACT_TRANSPORT_BYTE_METER_REQUIRED')
    return nullcontext() if byte_meter is None else byte_meter.guard()


def _sha(raw,byte_meter=None):
    return startup._sha(raw) if byte_meter is None else byte_meter.sha256(raw,label='transport_digest')


def _canonical(value,byte_meter=None):
    return startup._canonical(value) if byte_meter is None else byte_meter.json_bytes(value,label='transport_json')


def _json(raw,byte_meter=None):
    return startup._json(raw) if byte_meter is None else byte_meter._codec(raw,'transport_parse',startup._json)


def _identity(d,byte_meter):
    if byte_meter is None:return
    i=byte_meter.identity;ctx=d['binding_context']
    _require(type(ctx) is dict and ctx.get('context_id')==i.context_id and ctx.get('grid_sha256')==i.grid_sha256
        and d['origin_index']==i.origin_index and d['execution_sha256']==i.execution_sha256
        and d['binding_sha256']==i.binding_sha256,'TRANSPORT_COUNTER_RECORD_CONTEXT_CHANGED')


def consumer_source_plan(source_manifest_raw,*,byte_meter=None):
    """Project annotated source entries to the existing three-field interface."""
    with startup._scope(byte_meter):
        return startup._consumer_source_plan(startup._sources(source_manifest_raw,byte_meter),byte_meter)


def _bytes(value,byte_meter=None):
    _require(type(value) is bytes and 0<len(value)<=pre.MAX_BYTES,'SEALED_TRANSPORT_COMPONENT_BYTES_REQUIRED')
    return base64.b64encode(value).decode('ascii') if byte_meter is None else byte_meter.base64_encode(value,label='transport_base64')


def _decode_bytes(value,byte_meter=None,*,expected_size=None):
    _require(type(value) is str,'TRANSPORT_BASE64_TEXT_REQUIRED')
    if byte_meter is not None:
        size=3*(len(value)//4)-(len(value)-len(value.rstrip('=')))
        _require(0<size<=pre.MAX_BYTES,'BOUNDED_TRANSPORT_COMPONENT_REQUIRED')
        return byte_meter.base64_decode(value,expected_size=size if expected_size is None else expected_size,label='transport_decode')
    try:raw=base64.b64decode(value,validate=True)
    except (ValueError,TypeError) as error:raise ValueError('INVALID_TRANSPORT_BASE64') from error
    _require(0<len(raw)<=pre.MAX_BYTES,'BOUNDED_TRANSPORT_COMPONENT_REQUIRED')
    return raw


def _float(value):
    _require(type(value) is str,'EXACT_HEX_FLOAT_REQUIRED')
    try:result=float.fromhex(value)
    except (ValueError,OverflowError) as error:raise ValueError('INVALID_TRANSPORT_SCALAR') from error
    _require(isfinite(result) and result.hex()==value,'CANONICAL_FINITE_HEX_FLOAT_REQUIRED')
    return result


def _array(array,np,byte_meter=None):
    _require(type(array) is np.ndarray and array.shape==(1,) and not array.flags.writeable
        and array.dtype.kind=='f' and array.dtype.itemsize in (4,8) and bool(np.isfinite(array).all()),
        'ORIGINAL_READONLY_FLOAT_INPUT_VECTOR_REQUIRED')
    raw=array.tobytes(order='C') if byte_meter is None else byte_meter.copy_buffer(array,order='C',label='transport_array')
    return dict(dtype=array.dtype.str,shape=[1],data_b64=_bytes(raw,byte_meter))


def _array_bytes(row,byte_meter=None):
    _require(type(row) is dict and set(row)=={'dtype','shape','data_b64'}
        and type(row['dtype']) is str and re.fullmatch('[<>]f[48]',row['dtype']) is not None
        and type(row['shape']) is list and len(row['shape'])==1
        and type(row['shape'][0]) is int and row['shape'][0]==1,'EXACT_TRANSPORT_FLOAT_VECTOR_REQUIRED')
    raw=_decode_bytes(row['data_b64'],byte_meter=byte_meter,expected_size=int(row['dtype'][-1]))
    _require(len(raw)==int(row['dtype'][-1]),'TRANSPORT_ARRAY_BYTE_COUNT_CHANGED')
    return raw


def _checked_plan(plan):
    _require(type(plan) is executor.PreparedOriginExecution and plan.runtime_admitted is False
        and plan.scientific_acceptance is False and plan.model_activation is False,'UNADMITTED_INPUT_PLAN_REQUIRED')
    checked=executor.prepare_origin_execution(plan.binding,plan.request,plan.source_plan)
    _require(plan.execution_sha256==checked.execution_sha256,'INPUT_EXECUTION_PLAN_CHANGED')
    _require(type(plan.request.origin_index) is int and plan.request.origin_index==0
        and plan.request.context.province_order==('A','B') and plan.request.context.entering_iteration==2,
        'ONLY_A_ZERO_ROUND2_TRANSPORT_SUPPORTED')


def encode_worker_input_transport(plan,*,original_packet,expected_original_packet_sha256,wage_artifacts,np,byte_meter=None):
    with _scope(byte_meter):
        _checked_plan(plan)
        _identity(dict(binding_context=asdict(plan.request.context),origin_index=plan.request.origin_index,
            execution_sha256=plan.execution_sha256,binding_sha256=plan.binding.binding_sha256),byte_meter)
        if byte_meter is not None:_require(_sha(plan.source_plan,byte_meter)==byte_meter.identity.source_manifest_sha256,
            'TRANSPORT_COUNTER_SOURCE_PLAN_CHANGED')
        _require(startup._digest(expected_original_packet_sha256) and type(original_packet) is bytes
            and _sha(original_packet,byte_meter=byte_meter)==expected_original_packet_sha256,'ORIGINAL_PACKET_EXTERNAL_PIN_MISMATCH')
        record=plan.binding.record;saved=record.saved_observation
        observation=obs.reconcile_outer_wage_observation(record.envelope.context,wage_artifacts,saved.evidence_pins)
        _require(observation.receipt_sha256==saved.receipt_sha256,'TRANSPORT_WAGE_OBSERVATION_CHANGED')
        pins={p.role:p for p in saved.evidence_pins}
        artifacts=[dict(role=a.role,byte_count=pins[a.role].byte_count,sha256=pins[a.role].sha256,data_b64=_bytes(a.data,byte_meter=byte_meter))
            for a in sorted(wage_artifacts,key=lambda a:a.role)]
        request=plan.request;values=dict(r_a=request.inputs.r_a,r_b=request.inputs.r_b,
            transfer_income=request.transfer_income,borrowing_rate_gap=request.borrowing_rate_gap)
        _require(all(type(v) is float and isfinite(v) for v in values.values()),'EXACT_ORIGINAL_FLOAT_SCALARS_REQUIRED')
        body=dict(schema=SCHEMA,scope=SCOPE,origin_index=0,binding_context=asdict(request.context),
            wage_context=asdict(record.envelope.context),wage_artifacts=artifacts,
            original_packet_b64=_bytes(original_packet,byte_meter=byte_meter),original_packet_sha256=expected_original_packet_sha256,
            entering_snapshot_b64=_bytes(plan.binding.entering_snapshot,byte_meter=byte_meter),source_plan_b64=_bytes(plan.source_plan,byte_meter=byte_meter),
            scalars={k:v.hex() for k,v in values.items()},arrays={k:_array(getattr(request.inputs,k),np,byte_meter=byte_meter) for k in ('wages','labor_weights')},
            binding_sha256=plan.binding.binding_sha256,execution_sha256=plan.execution_sha256,
            wage_observation_sha256=saved.receipt_sha256,**dict.fromkeys(FLAGS,False))
        raw=_canonical(dict(body,payload_sha256=_sha(_canonical(body,byte_meter=byte_meter),byte_meter=byte_meter)),byte_meter=byte_meter)+b'\n'
        _require(len(raw)<=2*1024*1024,'WORKER_TRANSPORT_SIZE_LIMIT')
        return raw


def inspect_worker_input_transport(raw,*,expected_sha256,byte_meter=None):
    with _scope(byte_meter):
        _require(type(raw) is bytes and startup._digest(expected_sha256) and _sha(raw,byte_meter=byte_meter)==expected_sha256,'TRANSPORT_EXTERNAL_PIN_MISMATCH')
        d=_json(raw,byte_meter=byte_meter)
        _require(set(d)==FIELDS and d['schema']==SCHEMA and d['scope']==SCOPE
            and type(d['origin_index']) is int and d['origin_index']==0
            and all(d[k] is False for k in FLAGS),'EXACT_UNADMITTED_WORKER_TRANSPORT_REQUIRED')
        _identity(d,byte_meter)
        body={k:v for k,v in d.items() if k!='payload_sha256'}
        _require(_sha(_canonical(body,byte_meter=byte_meter),byte_meter=byte_meter)==d['payload_sha256'],'TRANSPORT_PAYLOAD_DIGEST_CHANGED')
        _require(type(d['scalars']) is dict and set(d['scalars'])==set(SCALARS),'EXPLICIT_TRANSPORT_SCALARS_REQUIRED')
        for v in d['scalars'].values():_float(v)
        _require(type(d['arrays']) is dict and set(d['arrays'])=={'wages','labor_weights'},'EXPLICIT_ORIGINAL_INPUT_ARRAYS_REQUIRED')
        for row in d['arrays'].values():_array_bytes(row,byte_meter=byte_meter)
        for key in ('original_packet_sha256','binding_sha256','execution_sha256','wage_observation_sha256'):
            _require(startup._digest(d[key]),'TRANSPORT_IDENTITY_DIGEST_REQUIRED')
        _require(_sha(_decode_bytes(d['original_packet_b64'],byte_meter=byte_meter),byte_meter=byte_meter)==d['original_packet_sha256'],'TRANSPORT_ORIGINAL_PACKET_CHANGED')
        snapshot=_decode_bytes(d['entering_snapshot_b64'],byte_meter=byte_meter);source=_decode_bytes(d['source_plan_b64'],byte_meter=byte_meter)
        if byte_meter is not None:_require(_sha(source,byte_meter)==byte_meter.identity.source_manifest_sha256,
            'TRANSPORT_COUNTER_SOURCE_PLAN_CHANGED')
        _require(type(d['binding_context']) is dict and type(d['wage_context']) is dict,'EXACT_WORKER_CONTEXTS_REQUIRED')
        context=dict(d['binding_context'])
        for k in ('province_order','grid_shape','grid_axes'):
            _require(type(context.get(k)) is list,'EXPLICIT_CONTEXT_AXES_REQUIRED');context[k]=tuple(context[k])
        ctx=contexts.BindingContext(**context)
        _require(ctx.province_order==('A','B') and ctx.entering_iteration==2 and _sha(snapshot,byte_meter=byte_meter)==ctx.snapshot_sha256,
            'TRANSPORT_SAME_A_ROUND2_SNAPSHOT_REQUIRED')
        rows=d['wage_artifacts']
        _require(type(rows) is list and len(rows)==len(obs.ROLES)
            and all(type(r) is dict and set(r)=={'role','byte_count','sha256','data_b64'} for r in rows)
            and {r['role'] for r in rows}==set(obs.ROLES),'EXACT_SAVED_WAGE_ARTIFACT_ROLES_REQUIRED')
        for r in rows:
            data=_decode_bytes(r['data_b64'],byte_meter=byte_meter)
            _require(type(r['byte_count']) is int and r['byte_count']==len(data) and _sha(data,byte_meter=byte_meter)==r['sha256'],
                'TRANSPORT_WAGE_ARTIFACT_PIN_CHANGED')
        return d


@dataclass(frozen=True,init=False)
class RehydratedWorkerInput:
    plan: object
    original_packet: bytes
    transport_raw: bytes
    runtime_admitted: bool=field(default=False,init=False)

    def __init__(self,*_args,**_kwargs):raise ValueError('WORKER_INPUT_REHYDRATION_FACTORY_REQUIRED')


def decode_worker_input_transport(raw,*,expected_sha256,np,adapter,byte_meter=None):
    with _scope(byte_meter):
        d=inspect_worker_input_transport(raw,expected_sha256=expected_sha256,byte_meter=byte_meter)
        wage_context=dict(d['wage_context']);wage_context['province_order']=tuple(wage_context['province_order'])
        wc=pre.WageInvocationContext(**wage_context)
        artifacts=tuple(obs.OuterObservationArtifact(r['role'],_decode_bytes(r['data_b64'],byte_meter=byte_meter)) for r in d['wage_artifacts'])
        pins=tuple(obs.OuterObservationPin(r['role'],r['byte_count'],r['sha256']) for r in d['wage_artifacts'])
        observed=obs.reconcile_outer_wage_observation(wc,artifacts,pins)
        envelope=pre.PendingWageEnvelope(wc,wc.source_bundle_sha256,observed.inputs,_sha(observed.output_bytes,byte_meter=byte_meter),len(observed.output_bytes))
        record=wages.bind_saved_production_wage_observation(wages.adapt_production_wage_payload(envelope,
            observed.output_bytes,expected_context=wc),observed)
        context=dict(d['binding_context'])
        for k in ('province_order','grid_shape','grid_axes'):context[k]=tuple(context[k])
        ctx=contexts.BindingContext(**context);vectors={}
        for key,row in d['arrays'].items():
            vectors[key]=np.frombuffer(_array_bytes(row,byte_meter=byte_meter),dtype=np.dtype(row['dtype'])).reshape(1)
            _require(bool(np.isfinite(vectors[key]).all()),'FINITE_TRANSPORT_ARRAY_REQUIRED')
        values={k:_float(v) for k,v in d['scalars'].items()}
        inputs=adapter.Temp31NetWageInputs(values['r_a'],values['r_b'],vectors['wages'],vectors['labor_weights'],record,
            0,ctx.context_id,ctx.province_order)
        for key,row in d['arrays'].items():
            value=getattr(inputs,key)
            _require(value.dtype.str==row['dtype'] and value.shape==(1,) and not value.flags.writeable
                and (value.tobytes(order='C') if byte_meter is None else byte_meter.copy_buffer(value,order='C',label='transport_check_array'))==_array_bytes(row,byte_meter=byte_meter),'REHYDRATION_MUST_PRESERVE_INPUT_VECTOR_BYTES')
        request=adapter.OriginHouseholdRequest(ctx,0,inputs,values['transfer_income'],values['borrowing_rate_gap'])
        source=_decode_bytes(d['source_plan_b64'],byte_meter=byte_meter)
        declaration=executor._canonical(dict(kind='DECLARED_CONSUMER_SOURCE_MANIFEST_NOT_VERIFIED',files=_json(source,byte_meter=byte_meter)['files']))
        binding=wages.prepare_pending_wage_consumer_binding(record,ctx,_decode_bytes(d['entering_snapshot_b64'],byte_meter=byte_meter),
            origin_index=0,consumer_manifest=declaration)
        plan=executor.prepare_origin_execution(binding,request,source)
        _require(plan.binding.binding_sha256==d['binding_sha256'] and plan.execution_sha256==d['execution_sha256']
            and observed.receipt_sha256==d['wage_observation_sha256'],'REHYDRATED_RECORD_OR_EXECUTION_IDENTITY_CHANGED')
        original=_decode_bytes(d['original_packet_b64'],byte_meter=byte_meter)
        checked=encode_worker_input_transport(plan,original_packet=original,expected_original_packet_sha256=d['original_packet_sha256'],
            wage_artifacts=artifacts,np=np,byte_meter=byte_meter)
        _require(_canonical(_json(checked,byte_meter=byte_meter),byte_meter=byte_meter)==_canonical(d,byte_meter=byte_meter),'EXACT_TRANSPORT_ROUND_TRIP_REQUIRED')
        result=object.__new__(RehydratedWorkerInput)
        for k,v in dict(plan=plan,original_packet=original,transport_raw=raw,runtime_admitted=False).items():object.__setattr__(result,k,v)
        return result
