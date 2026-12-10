"""Same-record dormant capsule/declaration binding, never launch authority.

Preparation is file-free. The explicit readback API only reads caller-named
artifacts; it creates no files/claims, calls no kernel and grants no runtime.
"""
from dataclasses import dataclass, field
import json
from math import isfinite
import os
from pathlib import Path
import stat
import struct
import sys

from . import outer_dormant_worker_entry as entry
from . import outer_worker_capsule as capsules
from . import outer_runtime_guards as guards
from . import outer_artifact_byte_meter as byte_accounting

counters=entry.startup.counters
_require=entry.startup._require
_canonical=entry.startup._canonical
ROLE_PATH='src/ch5_two_asset_hank/multi_province/outer_dormant_worker_entry.py'
DECLARATION_SCHEMA='CH5_CAPSULE_PYTHON_WORKER_DECLARATION_V1'
PATH_KEYS={'package_root','working_directory','python_executable','worker_path','startup_path',
    'transport_path','capsule_path','declaration_path','attempt_path'}


def _absolute(value):
    _require(type(value) is str and 0<len(value)<=4096 and '\0' not in value,'EXPLICIT_LAUNCH_PATH_REQUIRED')
    path=Path(value)
    _require(path.is_absolute() and '..' not in path.parts and str(path)==os.path.abspath(path)
        and all(':' not in p and p[-1] not in '. ' for p in path.parts[1:]),'CANONICAL_ABSOLUTE_LAUNCH_PATH_REQUIRED')
    _require(path.name.split('.')[0].upper() not in {'CON','PRN','AUX','NUL',
        *(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))},'LAUNCH_DEVICE_PATH_FORBIDDEN')
    return path


def _paths(paths,record):
    _require(type(paths) is dict and set(paths)==PATH_KEYS,'ALL_EXPLICIT_LAUNCH_PATHS_REQUIRED')
    parsed={k:_absolute(v) for k,v in paths.items()};root=parsed['package_root']
    _require(parsed['python_executable']==Path(sys.executable).absolute(),'CURRENT_FIXED_PYTHON_PATH_REQUIRED')
    for key in PATH_KEYS-{'package_root','python_executable'}:
        _require(parsed[key]==root or root in parsed[key].parents,'LAUNCH_ARTIFACT_OUTSIDE_PACKAGE_ROOT')
    keys=('worker_path','startup_path','transport_path','capsule_path','declaration_path','attempt_path')
    _require(len({str(parsed[k]).casefold() for k in keys})==len(keys)
        and all(parsed[k]!=root for k in keys),'LAUNCH_ARTIFACT_PATH_COLLISION')
    _require(parsed['worker_path'].name==Path(ROLE_PATH).name
        and parsed['attempt_path'].name==record+'.attempt.json','ENTRY_FILENAME_OR_ATTEMPT_RECORD_CHANGED')
    return parsed


def _environment(environment):
    _require(type(environment) is dict and environment and all(type(k) is str and k and '=' not in k and '\0' not in k
        and type(v) is str and '\0' not in v for k,v in environment.items()),'EXPLICIT_CHILD_ENVIRONMENT_REQUIRED')
    _require(len({k.upper() for k in environment})==len(environment) and environment.get('SystemRoot') and environment.get('PATH')
        and all(environment.get(k)=='1' for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS')),
        'FIXED_UNIQUE_CHILD_ENVIRONMENT_AND_THREADS_REQUIRED')


def request_projection(declaration):
    """Verify existing snapshot/record equalities; do not parse original packet."""
    entry._check_entry(declaration);t=entry.transport
    d=t.inspect_worker_input_transport(declaration.transport_raw,expected_sha256=declaration.transport_sha256)
    rows=t.obs.decode_saved_json(t._decode_bytes(d['entering_snapshot_b64']))
    _require(type(rows) is list and len(rows)==2 and type(rows[0]) is dict and rows[0].get('name')=='A',
        'PROJECTION_ENTERING_A_SNAPSHOT_REQUIRED')
    pairs={'r_a':'rah','r_b':'rb','transfer_income':'Tt','borrowing_rate_gap':'rb_gap'}
    for target,source in pairs.items():
        value=rows[0].get(source)
        _require(type(value) in (int,float) and isfinite(float(value))
            and float(value).hex()==d['scalars'][target],'TRANSPORT_SCALAR_SNAPSHOT_PROJECTION_CHANGED')
    wc=dict(d['wage_context']);wc['province_order']=tuple(wc['province_order']);wc=t.pre.WageInvocationContext(**wc)
    artifacts=tuple(t.obs.OuterObservationArtifact(r['role'],t._decode_bytes(r['data_b64'])) for r in d['wage_artifacts'])
    pins=tuple(t.obs.OuterObservationPin(r['role'],r['byte_count'],r['sha256']) for r in d['wage_artifacts'])
    observed=t.obs.reconcile_outer_wage_observation(wc,artifacts,pins)
    envelope=t.pre.PendingWageEnvelope(wc,wc.source_bundle_sha256,observed.inputs,
        t._sha(observed.output_bytes),len(observed.output_bytes))
    record=t.wages.bind_saved_production_wage_observation(t.wages.adapt_production_wage_payload(
        envelope,observed.output_bytes,expected_context=wc),observed)
    context=dict(d['binding_context'])
    for key in ('province_order','grid_shape','grid_axes'):context[key]=tuple(context[key])
    source=t._decode_bytes(d['source_plan_b64']);ex=t.executor
    manifest=ex._canonical(dict(kind='DECLARED_CONSUMER_SOURCE_MANIFEST_NOT_VERIFIED',files=json.loads(source)['files']))
    binding=ex.prepare_pending_wage_consumer_binding(record,t.contexts.BindingContext(**context),
        t._decode_bytes(d['entering_snapshot_b64']),origin_index=0,consumer_manifest=manifest)
    # The existing execution identity contains metadata only (no array objects).
    execution=ex._sha(ex._canonical(dict(binding_sha256=binding.binding_sha256,source_plan_sha256=ex._sha(source),
        phases=ex.PHASES,phase_limits=ex.LIMITS,scope=ex.SCOPE)))
    _require(observed.receipt_sha256==d['wage_observation_sha256'] and binding.binding_sha256==d['binding_sha256']
        and execution==d['execution_sha256'],'TRANSPORT_REBUILT_RECORD_BINDING_OR_EXECUTION_CHANGED')
    wages=t.obs.decode_saved_json(observed.output_bytes)
    def scalar(row):
        raw=t._array_bytes(row);value=struct.unpack(row['dtype'][0]+('f' if row['dtype'][-1]=='4' else 'd'),raw)[0]
        _require(isfinite(value),'FINITE_PROJECTED_VECTOR_REQUIRED');return value
    _require(type(wages) is list and len(wages)==2 and scalar(d['arrays']['wages'])==wages[0]
        and scalar(d['arrays']['labor_weights'])==1.0,'TRANSPORT_WAGE_OR_UNIT_WEIGHT_PROJECTION_CHANGED')
    mappings=[dict(target=k,source='entering_snapshot[A].'+v) for k,v in pairs.items()]
    mappings.extend((dict(target='wages',source='sealed_wage_record.output[A]'),
        dict(target='labor_weights',source='existing_single_origin_unit_weight_contract')))
    return _canonical(dict(scope='EXISTING_SNAPSHOT_AND_RECORD_PROJECTION_NOT_ORIGINAL_PACKET_SCHEMA',field_mappings=mappings,
        snapshot_and_record_equalities_checked=True,record_binding_execution_metadata_rebuilt=True,original_packet_semantic_mapping=None,
        actual_original_packet_interpreted=False,original_packet_sha256=d['original_packet_sha256'],
        runtime_admitted=False,scientific_acceptance=False))


@dataclass(frozen=True,init=False)
class PreparedDormantLaunchPackage:
    entry: object
    entry_source_raw: bytes
    source_sha256: str
    paths_json: bytes
    environment_json: bytes
    python_executable_sha256: str
    output_target_sha256: str
    capsule_raw: bytes
    declaration_raw: bytes
    identity: object
    artifacts: tuple
    projection_json: bytes
    receipt_json: bytes
    runtime_admitted: bool=field(default=False,init=False)

    def __init__(self,*_args,**_kwargs):raise ValueError('DORMANT_LAUNCH_PACKAGE_FACTORY_REQUIRED')


def prepare_dormant_launch_package(entry,*,entry_source_raw,expected_entry_source_sha256,paths,
        python_executable_sha256,environment,output_target_sha256):
    entry_module=globals()['entry'];entry_module._check_entry(entry);t=entry_module.transport
    _require(type(entry_source_raw) is bytes and entry_module.startup._digest(expected_entry_source_sha256)
        and capsules.sha(entry_source_raw)==expected_entry_source_sha256,'DORMANT_ENTRY_EXTERNAL_SOURCE_PIN_CHANGED')
    contract=entry_module.startup.decode_worker_startup_contract(entry.startup_contract_raw,expected_sha256=entry.startup_sha256)
    source=entry_module.startup._json(contract.source_manifest_raw)
    selected=[r for r in source['files'] if r['path']==ROLE_PATH]
    _require(len(selected)==1 and selected[0]['sha256']==expected_entry_source_sha256
        and selected[0]['byte_count']==len(entry_source_raw),'ENTRY_SOURCE_NOT_IN_SAME_STARTUP_MANIFEST')
    _require(entry_module.startup._digest(python_executable_sha256) and entry_module.startup._digest(output_target_sha256),
        'EXPLICIT_EXECUTABLE_AND_OUTPUT_TARGET_DIGESTS_REQUIRED')
    d=t.inspect_worker_input_transport(entry.transport_raw,expected_sha256=entry.transport_sha256)
    parsed=_paths(paths,d['binding_sha256']);_environment(environment)
    projection=request_projection(entry)
    argv=[str(parsed['startup_path']),entry.startup_sha256,str(parsed['transport_path']),entry.transport_sha256]
    source_plan_sha=capsules.sha(t._decode_bytes(d['source_plan_b64']))
    capsule=capsules.encode_worker_capsule(entry_source_raw,filename=parsed['worker_path'].name,argv=argv,
        execution_sha256=d['execution_sha256'],source_manifest_sha256=source_plan_sha,record_sha256=d['binding_sha256'])
    declaration=_canonical(dict(schema=DECLARATION_SCHEMA,worker_path=str(parsed['worker_path']),
        worker_sha256=expected_entry_source_sha256,python_executable=str(parsed['python_executable']),
        python_executable_sha256=python_executable_sha256,working_directory=str(parsed['working_directory']),
        argv=argv,environment=dict(environment),capsule_path=str(parsed['capsule_path']),capsule_sha256=capsules.sha(capsule),
        attempt_path=str(parsed['attempt_path']),bootstrap_sha256=capsules.sha(capsules.BOOTSTRAP_SOURCE.encode())))+b'\n'
    identity=counters.CounterIdentity(d['binding_context']['context_id'],0,d['execution_sha256'],source_plan_sha,
        d['binding_sha256'],capsules.sha(declaration),output_target_sha256,d['binding_context']['grid_sha256'])
    counters._identity_bytes(identity);capsules.check_context(capsules.decode_worker_capsule(capsule,capsules.sha(capsule)),identity)
    artifacts=(('entry_source',str(parsed['worker_path']),entry_source_raw),('startup',str(parsed['startup_path']),entry.startup_contract_raw),
        ('transport',str(parsed['transport_path']),entry.transport_raw),('capsule',str(parsed['capsule_path']),capsule),
        ('declaration',str(parsed['declaration_path']),declaration))
    receipt=_canonical(dict(scope='DORMANT_STATIC_LAUNCH_PACKAGE_NOT_RUN_AUTHORITY',capsule_sha256=capsules.sha(capsule),
        declaration_sha256=capsules.sha(declaration),startup_sha256=entry.startup_sha256,transport_sha256=entry.transport_sha256,
        counter_identity_sha256=capsules.sha(counters._identity_bytes(identity)),attempt_reserved=False,
        actual_original_packet_interpreted=False,actual_trusted_global_claim_ledger_qualified=False,
        actual_OS_backend_qualified=False,complete_byte_accounting=False,actual_limits=dict.fromkeys(counters.LIMIT_KEYS),
        **dict.fromkeys(counters.FALSE_FLAGS,False)))
    result=object.__new__(PreparedDormantLaunchPackage)
    values=dict(entry=entry,entry_source_raw=entry_source_raw,source_sha256=expected_entry_source_sha256,
        paths_json=_canonical({k:str(v) for k,v in parsed.items()}),environment_json=_canonical(environment),
        python_executable_sha256=python_executable_sha256,output_target_sha256=output_target_sha256,
        capsule_raw=capsule,declaration_raw=declaration,identity=identity,artifacts=artifacts,projection_json=projection,
        receipt_json=receipt,runtime_admitted=False)
    for k,v in values.items():object.__setattr__(result,k,v)
    return result


def _check(package):
    _require(type(package) is PreparedDormantLaunchPackage and package.runtime_admitted is False,'EXACT_UNADMITTED_LAUNCH_PACKAGE_REQUIRED')
    fresh=prepare_dormant_launch_package(package.entry,entry_source_raw=package.entry_source_raw,
        expected_entry_source_sha256=package.source_sha256,paths=json.loads(package.paths_json),
        python_executable_sha256=package.python_executable_sha256,environment=json.loads(package.environment_json),
        output_target_sha256=package.output_target_sha256)
    _require(all(getattr(fresh,k)==getattr(package,k) for k in ('capsule_raw','declaration_raw','artifacts','projection_json','receipt_json'))
        and counters._identity_bytes(package.identity)==counters._identity_bytes(fresh.identity),'DORMANT_LAUNCH_PACKAGE_CONTENT_CHANGED')


def _safe_directory(path):
    result=[]
    for p in reversed((path,*path.parents)):
        info=os.lstat(p);attributes=getattr(info,'st_file_attributes',None)
        _require(os.name!='nt' or attributes is not None,'LAUNCH_REPARSE_STATE_UNKNOWN')
        _require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode) and not (attributes or 0)&1024,
            'LAUNCH_DIRECTORY_REPARSE_OR_TYPE_STOP')
        result.append((info.st_dev,info.st_ino))
    return tuple(result)


def _read_bound(path,limit):
    before=guards._regular_path(path)
    _require(0<before.st_size<=limit,'BOUNDED_MATERIALIZED_LAUNCH_FILE_REQUIRED')
    with path.open('rb') as stream:
        opened=os.fstat(stream.fileno())
        _require((before.st_dev,before.st_ino,before.st_size)==(opened.st_dev,opened.st_ino,opened.st_size),
            'MATERIALIZED_LAUNCH_OPEN_IDENTITY_CHANGED')
        raw=stream.read(limit+1)
    after=guards._regular_path(path)
    stamp=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    _require(stamp(before)==stamp(after) and len(raw)==before.st_size,'MATERIALIZED_LAUNCH_FILE_CHANGED_DURING_READ')
    return raw


def verify_materialized_launch_package(package,*,byte_meter=None):
    """Explicit read-only preflight; never create/consume/repair an attempt."""
    if byte_meter is None:return _verify_materialized_launch_package(package,None)
    _require(type(byte_meter) is byte_accounting.ArtifactByteMeter
        and type(package) is PreparedDormantLaunchPackage and byte_meter.identity is package.identity,
        'SAME_LAUNCH_COUNTER_BYTE_METER_REQUIRED')
    with byte_meter.guard():return _verify_materialized_launch_package(package,byte_meter)


def _verify_materialized_launch_package(package,byte_meter):
    _check(package);paths={k:Path(v) for k,v in json.loads(package.paths_json).items()}
    directories={p:_safe_directory(p) for p in {paths['package_root'],paths['working_directory'],paths['attempt_path'].parent}}
    if os.path.lexists(paths['attempt_path']):raise FileExistsError('EXISTING_ATTEMPT_RECORD_PRESERVED_NOT_REBOUND')
    def read(path,limit):
        return _read_bound(path,limit) if byte_meter is None else byte_meter.read_file(path,limit,label=path.name)
    for role,path,expected in package.artifacts:
        _require(read(Path(path),2*1024*1024)==expected,'MATERIALIZED_LAUNCH_ARTIFACT_BYTES_CHANGED:'+role)
    executable=read(paths['python_executable'],64*1024*1024)
    digest=capsules.sha(executable) if byte_meter is None else byte_meter.sha256(executable,label='python_executable')
    _require(digest==package.python_executable_sha256,
        'MATERIALIZED_FIXED_EXECUTABLE_DIGEST_CHANGED')
    if byte_meter is not None:
        entry._check_entry(package.entry,byte_meter=byte_meter)
        capsule=capsules.decode_worker_capsule(package.capsule_raw,
            capsules.sha(package.capsule_raw,byte_meter=byte_meter),byte_meter=byte_meter)
        capsules.check_context(capsule,package.identity,byte_meter=byte_meter)
    _require(all(_safe_directory(p)==identity for p,identity in directories.items()),'MATERIALIZED_LAUNCH_DIRECTORY_IDENTITY_CHANGED')
    if os.path.lexists(paths['attempt_path']):raise FileExistsError('ATTEMPT_RECORD_APPEARED_DURING_READBACK')
    return _canonical(dict(scope='READ_ONLY_DECLARED_LAUNCH_ARTIFACTS_NOT_RUNTIME_PROOF',materialized_declared_bytes_verified=True,
        artifact_count=len(package.artifacts),attempt_reserved=False,actual_OS_backend_qualified=False,
        selected_payload_reads_and_executable_digest_metered=byte_meter is not None,complete_byte_accounting=False,
        **(dict(transport_and_capsule_codecs_metered=True,startup_and_source_projection_codecs_metered=True) if byte_meter is not None else {}),
        actual_trusted_global_claim_ledger_qualified=False,**dict.fromkeys(counters.FALSE_FLAGS,False)))


def execute_dormant_launch_package(package):
    _check(package)
    raise ValueError('DORMANT_LAUNCH_PACKAGE_RUNTIME_NOT_ADMITTED')
