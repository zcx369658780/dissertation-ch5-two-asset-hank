"""Join dormant launch pins to a guarded same-record root/output replay.

Only the private injected-backend seam replays declared events and synthetic
output. No launcher, claim ledger, native API or scientific backend is installed.
Materialized launch verification and actual runtime admission remain separate.
"""
from dataclasses import dataclass, field
import json
from pathlib import Path

from . import outer_dormant_launch_package as launch
from . import outer_worker_return_binding as roots

counters=roots.counters
_require=launch._require
_sha=launch.capsules.sha


def _references(package,entry,returned):
    phase=returned.phase_binding;target=returned.output_target
    return (package,entry,returned,phase,phase.counter,phase.identity,target,target.plan,target.plan.request)


def _key(package,entry,returned):
    _require(type(package) is launch.PreparedDormantLaunchPackage
        and type(entry) is launch.entry.RehydratedWorkerEntry and type(returned) is roots.WorkerReturnBinding,
        'EXACT_DORMANT_LAUNCH_ENTRY_RETURN_REQUIRED')
    launch._check(package);entry.check();roots.outputs._check_target(returned.output_target)
    phase=returned.phase_binding;target=returned.output_target
    _require(package.entry is entry.declaration and target.plan is entry.inputs.plan
        and phase.request is entry.inputs.plan.request and phase.identity is package.identity,
        'DORMANT_LAUNCH_RETURN_SAME_ORIGINAL_OBJECTS_REQUIRED')
    root_key=roots._key(phase,target,returned._state.ticket)
    _require(root_key==returned._state.key_json,'DORMANT_LAUNCH_RETURN_ROOT_KEY_CHANGED')
    paths={k:Path(v) for k,v in json.loads(package.paths_json).items()};output=target.output_root/target.artifact_name
    _require(paths['package_root'] in output.parents and output not in
        {Path(p) for _,p,_ in package.artifacts}|{paths['attempt_path']},'OUTPUT_ALIASES_OR_ESCAPES_LAUNCH_ARTIFACTS')
    return counters._canonical(dict(launch_receipt_sha256=_sha(package.receipt_json),
        startup_sha256=package.entry.startup_sha256,transport_sha256=package.entry.transport_sha256,
        capsule_sha256=_sha(package.capsule_raw),launch_declaration_sha256=_sha(package.declaration_raw),
        counter_identity_sha256=_sha(counters._identity_bytes(package.identity)),
        worker_entry_receipt_sha256=_sha(entry.receipt_json),root_binding_sha256=_sha(root_key)))


@dataclass
class _JoinState:
    references: tuple
    key_json: bytes
    status: str='PREPARED'
    failure: object=None
    root_snapshot: object=None
    admission_request_json: object=None


@dataclass(frozen=True)
class DormantLaunchReturnSnapshot:
    root_snapshot: object
    admission_request_json: object
    receipt_json: bytes


@dataclass(frozen=True,init=False)
class PreparedDormantLaunchReturn:
    launch_package: object
    worker_entry: object
    return_binding: object
    _state: _JoinState=field(repr=False)

    def __init__(self,*_args,**_kwargs):raise ValueError('DORMANT_LAUNCH_RETURN_FACTORY_REQUIRED')
    @property
    def status(self):return self._state.status

    def check(self):
        a=self._state;returned=self.return_binding
        _require(all(x is y for x,y in zip(_references(self.launch_package,self.worker_entry,returned),a.references))
            and getattr(a.references[4],'_dormant_launch_return_owner',None) is self,'DORMANT_LAUNCH_RETURN_OBJECT_CHANGED')
        _require(_key(self.launch_package,self.worker_entry,returned)==a.key_json,'DORMANT_LAUNCH_RETURN_PINS_CHANGED')

    def snapshot(self):
        a=self._state;pins=json.loads(a.key_json)
        output=None if a.root_snapshot is None else a.root_snapshot.output
        receipt=counters._canonical(dict(scope='OFFLINE_DORMANT_LAUNCH_RETURN_NOT_RUNTIME_ADMISSION',status=a.status,failure=a.failure,
            join_sha256=_sha(a.key_json),launch_declaration_sha256=pins['launch_declaration_sha256'],
            counter_identity_sha256=pins['counter_identity_sha256'],
            declared_output_artifact_sha256=None if output is None else output.artifact_sha256,
            actual_owner_run_decision=None,actual_grid_artifact=None,actual_grid_sha256=None,
            actual_worker_capsule=None,actual_worker_root_return=None,actual_C_g_artifact=None,
            actual_limits=dict.fromkeys(counters.LIMIT_KEYS),new_scientific_run_budget=0,
            materialized_launch_verified=False,actual_OS_backend_qualified=False,complete_byte_accounting=False,
            **dict.fromkeys(counters.FALSE_FLAGS,False)))
        return DormantLaunchReturnSnapshot(a.root_snapshot,a.admission_request_json,receipt)


def prepare_dormant_launch_return(launch_package,worker_entry,return_binding):
    key=_key(launch_package,worker_entry,return_binding);counter=return_binding.phase_binding.counter
    _require(return_binding.status=='PREPARED','UNUSED_DORMANT_ROOT_RETURN_REQUIRED');return_binding._check()
    _require(getattr(counter,'_dormant_launch_return_owner',None) is None,'DORMANT_LAUNCH_RETURN_ALREADY_BOUND')
    result=object.__new__(PreparedDormantLaunchReturn)
    state=_JoinState(_references(launch_package,worker_entry,return_binding),key)
    for k,v in dict(launch_package=launch_package,worker_entry=worker_entry,return_binding=return_binding,_state=state).items():
        object.__setattr__(result,k,v)
    counter._dormant_launch_return_owner=result
    return result


def execute_dormant_launch_return(binding):
    _require(type(binding) is PreparedDormantLaunchReturn,'EXACT_DORMANT_LAUNCH_RETURN_REQUIRED')
    raise ValueError('DORMANT_LAUNCH_RETURN_RUNTIME_NOT_ADMITTED')


class DormantLaunchReturnStopped(RuntimeError):
    def __init__(self,reason,snapshot):
        super().__init__(reason);self.snapshot=snapshot


def _replay_dormant_launch_return(binding,*,backend,sample_provider,np,byte_meter=None):
    """Private opaque-backend seam; never launches or consumes Owner authority.

    Failure closes this declared replay and retains its root journal and output.
    This local single-use binding is not a cross-process/global trusted ledger.
    """
    _require(type(binding) is PreparedDormantLaunchReturn and binding.status=='PREPARED','DORMANT_LAUNCH_RETURN_ALREADY_CONSUMED')
    a=binding._state;a.status='ATTEMPTED';counter=a.references[4]
    try:
        binding.check()
        _require(callable(sample_provider) and np is binding.worker_entry.roots['np'],'ORIGINAL_NUMPY_AND_EXPLICIT_SAMPLES_REQUIRED')
        def samples():
            binding.check();sample=sample_provider();binding.check();return sample
        codec={} if byte_meter is None else dict(byte_meter=byte_meter)
        a.root_snapshot=roots._execute_worker_return_binding(binding.return_binding,backend=backend,sample_provider=samples,np=np,**codec)
        binding.check()
        a.admission_request_json=roots.prepare_worker_admission_request(binding.return_binding)
        a.status='SEALED_OFFLINE_LAUNCH_RETURN'
        return binding.snapshot()
    except Exception as error:
        if isinstance(error,roots.WorkerReturnStopped):a.root_snapshot=error.snapshot
        a.status='STOPPED';a.failure=type(error).__name__+':'+str(error)
        if counter._status=='OPEN':
            try:counter._stop(a.failure)
            except counters.CounterReplayStopped:pass
        raise DormantLaunchReturnStopped(str(error),binding.snapshot()) from error
