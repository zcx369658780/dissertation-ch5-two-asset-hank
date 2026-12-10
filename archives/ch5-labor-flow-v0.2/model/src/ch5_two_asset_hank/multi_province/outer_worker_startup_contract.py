"""Pinned static startup/input contract, never an executable or run grant.

Retains source/adoption metadata bytes, without reading scientific payloads,
generating a grid, compiling/loading science or choosing numerical values.
"""
import base64
from contextlib import nullcontext
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import PurePosixPath
import re

from . import outer_counter_replay as counters
from . import outer_ha_blackbox_executor as executor
from . import outer_artifact_byte_meter as accounting

SCHEMA='CH5_STATIC_WORKER_STARTUP_CONTRACT_V1'
ARTIFACT_REQUIREMENTS={
    'input_packet':('exact adopted A/0 round-2 packet bytes and entering snapshot','no recompute/round/clip/retax/bootstrap19 substitution'),
    'wage_record':('same declared context/source/record and net-wage inputs','worker-local original input object retained through initializer/HJB/reply'),
    'grid_artifact':('actual immutable grid arrays/layout/hash','frozen definition alone is not an actual grid identity'),
    'worker_entry_source':('exact prospective scientific entry program and source role map','no substituted backend or frozen HA hook'),
    'worker_capsule':('same entry bytes/execution/source/record and externally pinned digest','capsule is not an Owner decision'),
    'launch_declaration':('fixed executable/capsule/argv/cwd/environment and output target','match same record and protection contract'),
    'python_environment':('current executable/dependency bytes and runtime binding','closed V2 evidence does not qualify this version'),
    'source_module_binding':('actual executed source/module/import/native binding','static manifest and toy class checks are insufficient'),
    'owner_run_decision':('applicable prospective finite Owner scope and fifteen explicit limits','input adoption and ordinary engineering are not run authority'),
    'trusted_claim_ledger':('trusted global durable consumption before protected launch','no directory reset, synthetic port, or local placeholder as authority'),
    'os_protection':('same Job/process identity and clock/limits/cleanup proof','injected telemetry is not live enforcement'),
    'worker_root_return':('actual same-record root return plus complete counter/protection evidence','phase metadata or exit code alone is insufficient'),
    'raw_Cg_output':('raw C/original g/original weights preserved and bound to request','exclusive output/readback and no Ct fallback or renormalization'),
    'strict_reference':('Owner-adopted scientific reference','no imported diagnostic or old reference acceptance'),
    'strict_thresholds':('Owner-defined strict metrics/units/stopping and acceptance criteria','no numerical defaults'),
}
_MP='src/ch5_two_asset_hank/multi_province/'
_ROOT=(_MP+'outer_worker_return_binding.py','_execute_worker_return_binding')
_HJB=(executor.SOURCE_ROLES['hjb'],'solve_temp31_netwage_hjb')
_KFE=(executor.SOURCE_ROLES['kfe'],'solve_matlab_faithful_stationary_kfe')
# An anchor locates existing code; it never asserts that an observer is installed.
_COVERAGE={
    'workers':('DECLARED_REPLAY_ONLY',(_MP+'outer_native_worker_backend.py','NativeWorkerBackend.create_suspended'),'actual finite grant, launch identity and durable one-attempt accounting'),
    'wall_clock_seconds':('INJECTED_TELEMETRY_ONLY',(_MP+'outer_worker_lifecycle.py','_tick'),'actual monotonic origin, hard deadline and protected cleanup'),
    'process_commit_bytes':('INJECTED_TELEMETRY_ONLY',(_MP+'outer_native_worker_backend.py','NativeWorkerBackend.read_process'),'actual process identity, commit sampling and OS limit proof'),
    'root_solve_entries':('NO_RUNTIME_OBSERVER',(executor.SOURCE_ROLES['initializer'],'temp31_asset_return_initial_arrays'),'complete repeated root-entry observation compatible with immutable HA'),
    'residual_evaluations':('NO_RUNTIME_OBSERVER',_HJB,'complete residual/callback observation; HJB phase count is insufficient'),
    'effective_return_entries':('NO_RUNTIME_OBSERVER',_HJB,'complete effective-return observation including repetitions and dependencies'),
    'hjb_iterations':('NO_RUNTIME_OBSERVER',_HJB,'actual iteration observations; a single phase return is not an iteration budget'),
    'sparse_solver_entries':('NO_RUNTIME_OBSERVER',_KFE,'complete sparse-solver entry and failure coverage, not only KFE phase metadata'),
    'native_subcalls':('NO_RUNTIME_OBSERVER',(_MP+'outer_native_worker_backend.py','NativeWorkerBackend._kernel'),'complete scientific/native closure; a Win32 API boundary is not that inventory'),
    'source_file_bytes_read':('PARTIAL_STATIC_SURFACES_ONLY',(_MP+'outer_runtime_guards.py','VerifiedSourceBytes.check'),'every initial/repeated read including loader and boundary checks charged before work'),
    'array_bytes_copied':('PARTIAL_STATIC_SURFACES_ONLY',(_MP+'outer_consumption_snapshot.py','_immutable_copy'),'all actual copies/materializations and simultaneous storage, without inferring a memory peak'),
    'serialization_and_digest_bytes':('PARTIAL_STATIC_SURFACES_ONLY',(_MP+'outer_consumption_snapshot.py','encode_consumption_snapshot'),'all repeated encodes/digests/base64/readbacks and their actual byte costs'),
    'output_bytes_written':('DECLARED_REPLAY_ONLY',_ROOT,'actual same-target writes and partial writes under applicable finite authority'),
    'output_bytes_read':('DECLARED_REPLAY_ONLY',_ROOT,'all actual same-target reads including extra consumers and changed-size failures'),
    'output_file_count':('DECLARED_REPLAY_ONLY',_ROOT,'all attempted output creation and retained partial files under the authoritative claim'),
}
_POINTWISE=dict(save_raw_C_and_original_g_separately=True,preserve_original_cell_weight=True,
    apply_original_Frisch_per_cell=True,integrate_after_pointwise_kernel=True,
    apply_existing_A1_pH=True,add_extra_z_factor=False)


def _require(ok,code):
    if not ok:raise ValueError(code)


def _scope(byte_meter):
    _require(byte_meter is None or type(byte_meter) is accounting.ArtifactByteMeter,'EXACT_STARTUP_BYTE_METER_REQUIRED')
    return nullcontext() if byte_meter is None else byte_meter.guard()


def _sha(raw,byte_meter=None):
    return hashlib.sha256(raw).hexdigest() if byte_meter is None else byte_meter.sha256(raw,label='startup_digest')
def _canonical(value,byte_meter=None):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode() if byte_meter is None else byte_meter.json_bytes(value,label='startup_json')
def _digest(value):return type(value) is str and re.fullmatch('[0-9a-f]{64}',value) is not None


def _parse_json(raw):
    _require(type(raw) is bytes and 0<len(raw)<=2*1024*1024,'EXACT_BOUNDED_STARTUP_METADATA_BYTES_REQUIRED')
    def pairs(items):
        result={}
        for k,v in items:
            _require(k not in result,'DUPLICATE_STARTUP_METADATA_KEY');result[k]=v
        return result
    def constant(_value):raise ValueError('NONFINITE_STARTUP_METADATA')
    value=json.loads(raw,object_pairs_hook=pairs,parse_constant=constant)
    _require(type(value) is dict,'STARTUP_METADATA_OBJECT_REQUIRED')
    return value


def _json(raw,byte_meter=None):
    return _parse_json(raw) if byte_meter is None else byte_meter._codec(raw,'startup_parse',_parse_json)


def _retained_bytes(text,byte_meter):
    if byte_meter is None:return base64.b64decode(text,validate=True)
    _require(type(text) is str,'EXACT_STARTUP_BASE64_TEXT_REQUIRED')
    size=3*(len(text)//4)-(len(text)-len(text.rstrip('=')))
    _require(0<size<=2*1024*1024,'BOUNDED_STARTUP_RETAINED_BYTES_REQUIRED')
    return byte_meter.base64_decode(text,expected_size=size,label='startup_retained_decode')


def _consumer_source_plan(source,byte_meter=None):
    """The existing three-field projection, with its original UTF8 encoding."""
    files=[{k:row[k] for k in ('path','sha256','byte_count')} for row in source['files']]
    value=dict(source,files=files)
    raw=executor._canonical(value) if byte_meter is None else byte_meter.json_utf8_bytes(value,label='source_plan_json')
    if byte_meter is not None:_require(byte_meter.identity.origin_index==0
        and _sha(raw,byte_meter)==byte_meter.identity.source_manifest_sha256,'STARTUP_COUNTER_SOURCE_PLAN_OR_ORIGIN_CHANGED')
    return raw


def _sources(raw,byte_meter=None):
    d=_json(raw,byte_meter=byte_meter)
    _require(d.get('kind')==executor.SOURCE_PLAN_KIND and d.get('source_roles')==executor.SOURCE_ROLES
        and d.get('runtime_admitted') is False and d.get('runtime_environment_verified') is False
        and all(d.get(k) is False for k in ('counts_enforced','all_native_subcalls_covered',
            'complete_module_dependency_closure')),'UNADMITTED_EXACT_STATIC_SOURCE_MANIFEST_REQUIRED')
    commit=d.get('source_snapshot_commit')
    _require(type(commit) is str and re.fullmatch('[0-9a-f]{40}',commit) is not None
        and d.get('engineering_code_candidate')==commit,'STARTUP_SOURCE_COMMIT_IDENTITY_CHANGED')
    _require(type(d.get('files')) is list and bool(d['files']),'STARTUP_SOURCE_FILES_REQUIRED')
    paths=set()
    for row in d['files']:
        _require(type(row) is dict,'STARTUP_SOURCE_ENTRY_REQUIRED')
        p=row.get('path');n=row.get('byte_count')
        _require(type(p) is str and p and '\\' not in p and ':' not in p and '..' not in PurePosixPath(p).parts
            and not PurePosixPath(p).is_absolute() and PurePosixPath(p).as_posix()==p
            and p.casefold() not in paths and type(n) is int and n>=0 and _digest(row.get('sha256')),
            'STARTUP_SOURCE_PIN_OR_PATH_INVALID')
        paths.add(p.casefold())
    anchors={a[1][0] for a in _COVERAGE.values()}|set(executor.SOURCE_ROLES.values())
    _require(anchors.issubset(paths),'STARTUP_COVERAGE_SOURCE_ANCHOR_MISSING')
    return d


def _adoptions(input_raw,pointwise_raw,byte_meter=None):
    d=_json(input_raw,byte_meter=byte_meter);p=_json(pointwise_raw,byte_meter=byte_meter)
    flags=('scientific_acceptance','FORMAL_SOURCE_FREEZE','consumer_ready','formal_ha_accepted','Results','model_activation','REAL_GE')
    _require(all(record.get(k) is False for record in (d,p) for k in flags),
        'ADOPTION_METADATA_IS_NOT_SCIENTIFIC_QUALIFICATION')
    _require(d.get('schema')=='ch5.outer_ha.input_adoption_decision.v1'
        and d.get('input_candidate_adopted') is True and d.get('origin')=='A'
        and type(d.get('origin_index')) is int and d['origin_index']==0
        and d.get('province_order')==['A','B'] and type(d.get('generated_after_iteration')) is int
        and d['generated_after_iteration']==1 and type(d.get('entering_iteration')) is int and d['entering_iteration']==2
        and d.get('exact_saved_values_required') is True
        and all(d.get(k) is False for k in ('other_origin_execution_allowed','recompute_round_clip_or_retax_allowed',
            'bootstrap19_substitution_allowed','scientific_run_authorized','grid_generation_authorized','consumer_permission_granted'))
        and type(d.get('new_run_budget')) is int and d['new_run_budget']==0
        and all(d.get(k) is None for k in ('actual_grid_sha256','strict_reference','strict_thresholds'))
        and _digest(d.get('candidate_packet_sha256')) and _digest(d.get('entering_snapshot_sha256')),
        'EXACT_UNADMITTED_ADOPTED_A_ROUND2_REFERENCE_REQUIRED')
    _require(p.get('schema')=='ch5.owner_pointwise_consumption_adoption.v1'
        and type(p.get('selected_scope')) is dict and set(p['selected_scope'])==set(_POINTWISE)
        and all(p['selected_scope'][k] is v for k,v in _POINTWISE.items()),'EXACT_OWNER_POINTWISE_REFERENCE_REQUIRED')
    return d


@dataclass(frozen=True,init=False)
class PreparedWorkerStartupContract:
    source_manifest_raw: bytes
    input_adoption_raw: bytes
    pointwise_adoption_raw: bytes
    expected_pins: tuple
    packet_json: bytes
    runtime_admitted: bool=field(default=False,init=False)

    def __init__(self,*_args,**_kwargs):raise ValueError('STARTUP_CONTRACT_FACTORY_REQUIRED')


def prepare_worker_startup_contract(source_manifest_raw,input_adoption_raw,pointwise_adoption_raw,*,
        expected_source_manifest_sha256,expected_input_adoption_sha256,expected_pointwise_adoption_sha256,byte_meter=None):
    with _scope(byte_meter):
        raws=(source_manifest_raw,input_adoption_raw,pointwise_adoption_raw)
        pins=(expected_source_manifest_sha256,expected_input_adoption_sha256,expected_pointwise_adoption_sha256)
        _require(all(type(raw) is bytes and _digest(pin) and _sha(raw,byte_meter=byte_meter)==pin for raw,pin in zip(raws,pins)),
            'STARTUP_EXTERNAL_METADATA_PIN_MISMATCH')
        source=_sources(source_manifest_raw,byte_meter=byte_meter)
        if byte_meter is not None:_consumer_source_plan(source,byte_meter)
        adoption=_adoptions(input_adoption_raw,pointwise_adoption_raw,byte_meter=byte_meter)
        _require(set(_COVERAGE)==set(counters.LIMIT_KEYS),'STARTUP_ALL_RESOURCE_CLASSES_REQUIRED')
        rows=[dict(metric=metric,evidence_scope=_COVERAGE[metric][0],
            source_anchors=[dict(path=_COVERAGE[metric][1][0],symbol=_COVERAGE[metric][1][1])],
            remaining_proof=_COVERAGE[metric][2],actual_limit=None,actual_observed=None,enforced=False,
            complete_runtime_coverage=False) for metric in counters.LIMIT_KEYS]
        names=('source_manifest_raw','input_adoption_raw','pointwise_adoption_raw')
        body=dict(schema=SCHEMA,scope='STATIC_STARTUP_ASSEMBLY_NOT_EXECUTABLE_OR_OWNER_PERMISSION',
            bindings=dict(source_manifest_sha256=pins[0],input_adoption_sha256=pins[1],pointwise_adoption_sha256=pins[2],
                source_commit=source['source_snapshot_commit'],source_file_count=len(source['files']),
                input_candidate_packet_sha256=adoption['candidate_packet_sha256'],
                entering_snapshot_sha256=adoption['entering_snapshot_sha256'],origin_index=0,province_order=['A','B'],
                generated_after_iteration=1,entering_iteration=2),
            retained_bytes_b64={name:(base64.b64encode(raw).decode('ascii') if byte_meter is None else byte_meter.base64_encode(raw,label='startup_retained_base64')) for name,raw in zip(names,raws)},
            actual_artifacts=dict.fromkeys(ARTIFACT_REQUIREMENTS),
            artifact_requirements=[dict(role=k,requirements=v) for k,v in ARTIFACT_REQUIREMENTS.items()],
            count_coverage=rows,is_executable=False,new_scientific_run_budget=0,complete_byte_accounting=False,
            actual_OS_backend_qualified=False,actual_trusted_global_claim_ledger_qualified=False,
            scientific_owner_decisions=['real p/units/labor incentives','RP and outer economic stopping',
                'strict scientific reference/thresholds','prospective finite scientific scope and applicable fifteen limits'],
            **dict.fromkeys(counters.FALSE_FLAGS,False))
        raw=_canonical(dict(body,payload_sha256=_sha(_canonical(body,byte_meter=byte_meter),byte_meter=byte_meter)),byte_meter=byte_meter)+b'\n'
        _require(len(raw)<=2*1024*1024,'ENCODED_STARTUP_CONTRACT_SIZE_LIMIT')
        result=object.__new__(PreparedWorkerStartupContract)
        for k,v in dict(zip(names,raws),expected_pins=pins,packet_json=raw,runtime_admitted=False).items():object.__setattr__(result,k,v)
        return result


def encode_worker_startup_contract(contract,*,byte_meter=None):
    with _scope(byte_meter):
        _require(type(contract) is PreparedWorkerStartupContract and contract.runtime_admitted is False
            and type(contract.expected_pins) is tuple and len(contract.expected_pins)==3,'EXACT_UNADMITTED_STARTUP_CONTRACT_REQUIRED')
        checked=prepare_worker_startup_contract(contract.source_manifest_raw,contract.input_adoption_raw,contract.pointwise_adoption_raw,
            expected_source_manifest_sha256=contract.expected_pins[0],expected_input_adoption_sha256=contract.expected_pins[1],
            expected_pointwise_adoption_sha256=contract.expected_pins[2],byte_meter=byte_meter)
        _require(contract.packet_json==checked.packet_json,'STARTUP_CONTRACT_CONTENT_CHANGED')
        return checked.packet_json


def decode_worker_startup_contract(raw,*,expected_sha256,byte_meter=None):
    with _scope(byte_meter):
        _require(type(raw) is bytes and _digest(expected_sha256) and _sha(raw,byte_meter=byte_meter)==expected_sha256,'STARTUP_EXTERNAL_PACKET_PIN_MISMATCH')
        d=_json(raw,byte_meter=byte_meter);stored=d.get('retained_bytes_b64');bindings=d.get('bindings')
        names=('source_manifest_raw','input_adoption_raw','pointwise_adoption_raw')
        _require(type(stored) is dict and set(stored)==set(names) and type(bindings) is dict,'EXACT_STARTUP_RETAINED_BYTES_REQUIRED')
        try:originals=[_retained_bytes(stored[k],byte_meter) for k in names]
        except (ValueError,TypeError) as error:raise ValueError('INVALID_STARTUP_RETAINED_BYTE_ENCODING') from error
        checked=prepare_worker_startup_contract(*originals,
            expected_source_manifest_sha256=bindings.get('source_manifest_sha256'),
            expected_input_adoption_sha256=bindings.get('input_adoption_sha256'),
            expected_pointwise_adoption_sha256=bindings.get('pointwise_adoption_sha256'),byte_meter=byte_meter)
        _require(_canonical(d,byte_meter=byte_meter)==_canonical(_json(checked.packet_json,byte_meter=byte_meter),byte_meter=byte_meter),'STARTUP_EXACT_NONAUTHORIZING_PACKET_REQUIRED')
        return checked


def execute_worker_startup_contract(contract):
    encode_worker_startup_contract(contract)
    raise ValueError('STATIC_WORKER_STARTUP_RUNTIME_NOT_ADMITTED')
