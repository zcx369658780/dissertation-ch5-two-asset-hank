"""Offline sealed-source/import/root composition, never real run authority.

The injected claim port implements only a synthetic reservation protocol. It
is not a trusted Owner ledger. Public execution remains unconditionally denied.
Tests load newly created toy bytes, not HA or a scientific worker program.
"""
from dataclasses import dataclass, field
import json
from pathlib import PurePosixPath
import re

from . import outer_worker_return_binding as roots
from . import outer_import_counter_link as imports
from . import outer_worker_capsule as capsules

counters=roots.counters
CLAIM_SCHEMA='CH5_OFFLINE_PACKAGE_CLAIM_RESPONSE_V1'
METHODS=('prepare','check_identity',*counters.PHASES)


def _require(ok,code):
    if not ok:raise ValueError(code)


def _key(returned,linked,capsule_raw,pin,module,cls):
    phase=returned.phase_binding; bundle=linked.bundle_plan
    _require(linked.counter is phase.counter and linked.identity is phase.identity,
             'PACKAGE_SAME_COUNTER_IDENTITY_REQUIRED')
    _require(bundle.verified.declaration==returned.output_target.plan.binding.consumer_manifest,
             'PACKAGE_EXACT_CONSUMER_SOURCE_DECLARATION_REQUIRED')
    _require(type(module) is str and module in bundle.module_paths
             and type(cls) is str and cls.isidentifier(),'PACKAGE_EXPLICIT_WORKER_CLASS_REQUIRED')
    capsule=capsules.decode_worker_capsule(capsule_raw,pin);capsules.check_context(capsule,phase.identity)
    path=bundle.module_paths[module];metadata=json.loads(capsule.metadata_json)
    _require(capsule.source==bundle.verified.files[path]
             and metadata['filename']==PurePosixPath(path).name and metadata['argv']==[],
             'PACKAGE_CAPSULE_SOURCE_OR_ENTRY_CHANGED')
    _require(roots._key(phase,returned.output_target,returned._state.ticket)==returned._state.key_json,
             'PACKAGE_ROOT_BINDING_CHANGED')
    return counters._canonical(dict(root_binding_sha256=capsules.sha(returned._state.key_json),
        bundle_declaration_sha256=capsules.sha(imports.bundles._key(bundle)),
        capsule_sha256=pin,worker_module=module,worker_class=cls))


@dataclass
class _PackageState:
    returned: object
    linked: object
    capsule_raw: bytes
    capsule_pin: str
    module: str
    cls: str
    samples: object
    key_json: bytes
    status: str='PREPARED'
    failure: object=None
    claim_attempted: bool=False
    claim_response: object=None
    claim_verified: bool=False
    backend: object=None
    methods_attested: bool=False
    root_snapshot: object=None


@dataclass(frozen=True)
class WorkerPackageSnapshot:
    root_snapshot: object
    import_snapshot: object
    receipt_json: bytes


@dataclass(frozen=True,init=False)
class PreparedWorkerPackage:
    return_binding: object
    import_link: object
    _state: _PackageState=field(repr=False)

    def __init__(self,*_args,**_kwargs):raise ValueError('WORKER_PACKAGE_FACTORY_REQUIRED')
    @property
    def status(self):return self._state.status

    def _check(self):
        a=self._state;counter=a.linked.counter
        _require(self.return_binding is a.returned and self.import_link is a.linked
                 and getattr(counter,'_worker_package_owner',None) is self
                 and a.linked._state.samples is a.samples,'WORKER_PACKAGE_OBJECT_CHANGED')
        _require(_key(a.returned,a.linked,a.capsule_raw,a.capsule_pin,a.module,a.cls)==a.key_json,
                 'WORKER_PACKAGE_PINS_CHANGED')
        imports.bundles._check_plan(a.linked.bundle_plan)
        roots.outputs._check_target(a.returned.output_target)
        if counter._status=='OPEN':a.returned._check()
        if a.linked.bundle is not None:
            a.linked.bundle.check()
            rows=a.linked._state.rows
            _require(tuple(r['raw'] for r in rows if r['completed_callback'])==a.linked.bundle.import_events
                     and counter._requested['module_import']==len(rows)
                     and counter._returned['module_import']==sum(r['returned'] for r in rows)
                     and counter._validated['module_import']==sum(r['validated'] for r in rows),
                     'PACKAGE_IMPORT_JOURNAL_CHANGED')
        if a.backend is not None:_attest_backend(self,a.backend)

    def snapshot(self):
        a=self._state;linked=a.linked.snapshot()
        receipt=counters._canonical(dict(scope='OFFLINE_SEALED_WORKER_PACKAGE_NOT_RUNTIME_ADMISSION',
            status=a.status,failure=a.failure,package_sha256=capsules.sha(a.key_json),
            synthetic_claim_attempted=a.claim_attempted,synthetic_claim_readback_verified=a.claim_verified,
            synthetic_claim_response_sha256=capsules.sha(a.claim_response) if type(a.claim_response) is bytes else None,
            worker_class_methods_source_attested=a.methods_attested,
            actual_trusted_global_claim_ledger_qualified=False,actual_worker_package_qualified=False,
            actual_OS_backend_qualified=False,complete_byte_accounting=False,
            counter_head_sha256=linked.counter_snapshot.last_event_sha256,
            **dict.fromkeys(counters.FALSE_FLAGS,False)))
        return WorkerPackageSnapshot(a.root_snapshot,linked,receipt)


def prepare_worker_package(return_binding,import_link,capsule_raw,*,expected_capsule_sha256,worker_module,worker_class):
    """Join existing preparations, compiling/loading no additional worker bytes."""
    _require(type(return_binding) is roots.WorkerReturnBinding and return_binding.status=='PREPARED'
             and type(import_link) is imports.ImportCounterLink and import_link.status=='PREPARED',
             'UNUSED_EXACT_ROOT_AND_IMPORT_PREPARATIONS_REQUIRED')
    return_binding._check();import_link._assert_link()
    counter=import_link.counter
    _require(getattr(counter,'_worker_package_owner',None) is None,'WORKER_PACKAGE_ALREADY_BOUND')
    key=_key(return_binding,import_link,capsule_raw,expected_capsule_sha256,worker_module,worker_class)
    result=object.__new__(PreparedWorkerPackage)
    state=_PackageState(return_binding,import_link,capsule_raw,expected_capsule_sha256,
        worker_module,worker_class,import_link._state.samples,key)
    for k,v in dict(return_binding=return_binding,import_link=import_link,_state=state).items():object.__setattr__(result,k,v)
    counter._worker_package_owner=result
    return result


def prepare_package_claim_request(package,claim_id):
    """Synthetic protocol request only; actual decision, grid and limits stay null."""
    _require(type(package) is PreparedWorkerPackage,'EXACT_WORKER_PACKAGE_REQUIRED')
    _require(type(claim_id) is str and re.fullmatch(r'OFFLINE_[A-Za-z0-9_-]{1,120}',claim_id) is not None,
             'EXPLICIT_OFFLINE_CLAIM_ID_REQUIRED')
    package._check();a=package._state
    return counters._canonical(dict(schema='CH5_PENDING_PACKAGE_CLAIM_REQUEST_V1',
        scope='OFFLINE_CLAIM_PROTOCOL_NOT_OWNER_AUTHORITY',claim_id=claim_id,
        package_sha256=capsules.sha(a.key_json),counter_identity=json.loads(counters._identity_bytes(a.linked.identity)),
        actual_owner_run_decision=None,actual_trusted_global_claim_ledger=None,actual_grid_sha256=None,
        actual_limits=dict.fromkeys(counters.LIMIT_KEYS),new_scientific_run_budget=0,
        **dict.fromkeys(counters.FALSE_FLAGS,False)))


def execute_worker_package(package):
    _require(type(package) is PreparedWorkerPackage,'EXACT_WORKER_PACKAGE_REQUIRED')
    raise ValueError('WORKER_PACKAGE_RUNTIME_NOT_ADMITTED')


def _attest_backend(package,backend):
    a=package._state;bound=a.linked.bundle.source_bindings[a.module]
    cls=vars(bound.module).get(a.cls)
    _require(type(cls) is type and type(backend) is cls,'EXACT_SOURCE_WORKER_CLASS_REQUIRED')
    for name in ('__init__',*METHODS):
        fn=vars(cls).get(name);method=getattr(backend,name,None)
        _require(fn is not None and getattr(fn,'__code__',None) is bound.code_bindings.get(a.cls+'.'+name)
                 and getattr(method,'__func__',None) is fn and getattr(method,'__self__',None) is backend
                 and name not in vars(backend),'WORKER_CLASS_METHOD_NOT_FROM_CAPTURED_SOURCE')


class WorkerPackageStopped(RuntimeError):
    def __init__(self,reason,snapshot):
        super().__init__(reason);self.snapshot=snapshot


def _execute_worker_package(package,*,claim_port,claim_id,backend_kwargs,np):
    """Private toy-only composition; no real ledger, OS backend or HA program.

    A consumed synthetic claim is never rolled back on later failure. Recreating
    a package/directory cannot reset a claim in the caller's shared test store.
    """
    _require(type(package) is PreparedWorkerPackage and package.status=='PREPARED','WORKER_PACKAGE_ALREADY_CONSUMED')
    a=package._state;a.status='ATTEMPTED';counter=a.linked.counter
    try:
        package._check();request=prepare_package_claim_request(package,claim_id)
        names=('reserve_once','read_claim');methods={k:getattr(claim_port,k,None) for k in names}
        _require(all(callable(fn) for fn in methods.values()),'EXPLICIT_OFFLINE_CLAIM_PORT_REQUIRED')
        keys={k:roots.phases._method_key(fn) for k,fn in methods.items()}
        def check_port():
            _require(all(all(x is y for x,y in zip(roots.phases._method_key(getattr(claim_port,k)),key))
                         for k,key in keys.items()),'CLAIM_PORT_METHOD_CHANGED')
        a.claim_attempted=True;a.claim_response=methods['reserve_once'](request);check_port()
        raw=a.claim_response
        _require(type(raw) is bytes and 0<len(raw)<=16384,'EXACT_BOUNDED_CLAIM_RESPONSE_REQUIRED')
        d=json.loads(raw,object_pairs_hook=capsules._pairs)
        _require(type(d) is dict and set(d)=={'schema','claim_id','request_sha256','reservation_id','status',
            'runtime_admitted','scientific_acceptance','trusted_global_ledger_verified'}
            and d['schema']==CLAIM_SCHEMA and d['claim_id']==claim_id
            and d['request_sha256']==capsules.sha(request)
            and type(d['reservation_id']) is str and re.fullmatch('[0-9a-f]{32}',d['reservation_id']) is not None
            and d['status']=='SYNTHETIC_RESERVED_NOT_RUN_AUTHORITY'
            and all(d[k] is False for k in ('runtime_admitted','scientific_acceptance','trusted_global_ledger_verified')),
            'EXACT_NONAUTHORIZING_CLAIM_RESPONSE_REQUIRED')
        readback=methods['read_claim'](claim_id)
        _require(type(readback) is bytes and readback==raw,'CLAIM_RESERVATION_READBACK_CHANGED');check_port()
        a.claim_verified=True;package._check()
        imports._execute_import_counter_link(a.linked);package._check()
        cls=vars(a.linked.bundle.modules[a.module]).get(a.cls)
        _require(type(cls) is type and type(backend_kwargs) is dict,'EXPLICIT_SOURCE_CLASS_AND_ARGUMENTS_REQUIRED')
        a.backend=cls(**backend_kwargs);_attest_backend(package,a.backend);a.methods_attested=True
        def samples():
            package._check();return a.samples()
        a.root_snapshot=roots._execute_worker_return_binding(a.returned,backend=a.backend,sample_provider=samples,np=np)
        package._check();a.status='SEALED_OFFLINE_PACKAGE'
        return package.snapshot()
    except Exception as error:
        if isinstance(error,roots.WorkerReturnStopped):a.root_snapshot=error.snapshot
        a.status='STOPPED';a.failure=type(error).__name__+':'+str(error)
        if counter._status=='OPEN':
            try:counter._stop(a.failure)
            except counters.CounterReplayStopped:pass
        raise WorkerPackageStopped(str(error),package.snapshot()) from error
