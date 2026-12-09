"""Dormant worker entry; CLI/public execution refuse before artifact I/O."""


def main(argv=None):
    raise ValueError('DORMANT_WORKER_ENTRY_RUNTIME_NOT_ADMITTED')


if __name__=='__main__':
    main()

# These metadata imports are deliberately unreachable through the standalone
# entry above. They do not import numerical dependencies or create a backend.
from dataclasses import dataclass, field

from . import outer_worker_startup_contract as startup
from . import outer_worker_input_transport as transport
from . import outer_runtime_guards as guards
from . import outer_artifact_byte_meter as accounting

_require=startup._require


@dataclass(frozen=True,init=False)
class PreparedWorkerEntry:
    startup_contract_raw: bytes
    transport_raw: bytes
    startup_sha256: str
    transport_sha256: str
    runtime_admitted: bool=field(default=False,init=False)

    def __init__(self,*_args,**_kwargs):raise ValueError('DORMANT_WORKER_ENTRY_FACTORY_REQUIRED')


def prepare_worker_entry(startup_contract_raw,transport_raw,*,expected_startup_sha256,expected_transport_sha256,byte_meter=None):
    with transport._scope(byte_meter):
        contract=startup.decode_worker_startup_contract(startup_contract_raw,expected_sha256=expected_startup_sha256,byte_meter=byte_meter)
        d=transport.inspect_worker_input_transport(transport_raw,expected_sha256=expected_transport_sha256,byte_meter=byte_meter)
        adopted=startup._json(contract.packet_json,byte_meter)['bindings']
        _require(d['original_packet_sha256']==adopted['input_candidate_packet_sha256']
            and transport._sha(transport._decode_bytes(d['entering_snapshot_b64'],byte_meter),byte_meter)==adopted['entering_snapshot_sha256']
            and transport._decode_bytes(d['source_plan_b64'],byte_meter)==transport.consumer_source_plan(contract.source_manifest_raw,byte_meter=byte_meter),
            'ENTRY_ADOPTED_INPUT_SNAPSHOT_OR_SOURCE_BINDING_CHANGED')
        result=object.__new__(PreparedWorkerEntry)
        for k,v in dict(startup_contract_raw=startup_contract_raw,transport_raw=transport_raw,
            startup_sha256=expected_startup_sha256,transport_sha256=expected_transport_sha256,runtime_admitted=False).items():
            object.__setattr__(result,k,v)
        return result


def _check_entry(entry,*,byte_meter=None):
    _require(type(entry) is PreparedWorkerEntry and entry.runtime_admitted is False,'EXACT_UNADMITTED_WORKER_ENTRY_REQUIRED')
    prepare_worker_entry(entry.startup_contract_raw,entry.transport_raw,
        expected_startup_sha256=entry.startup_sha256,expected_transport_sha256=entry.transport_sha256,byte_meter=byte_meter)


def execute_worker_entry(entry):
    _check_entry(entry)
    raise ValueError('DORMANT_WORKER_ENTRY_RUNTIME_NOT_ADMITTED')


@dataclass(frozen=True,init=False)
class RehydratedWorkerEntry:
    declaration: object
    inputs: object
    roots: object
    source_guard: object
    state_guard: object
    receipt_json: bytes
    _references: tuple=field(repr=False)

    def __init__(self,*_args,**_kwargs):raise ValueError('GUARDED_WORKER_ENTRY_FACTORY_REQUIRED')

    def check(self):
        _require(all(a is b for a,b in zip((self.declaration,self.inputs,self.roots,self.source_guard,self.state_guard),self._references)),
            'GUARDED_WORKER_ENTRY_OBJECT_CHANGED')
        _check_entry(self.declaration);self.source_guard.check();self.state_guard.check(**self.roots)
        _require(self.inputs.plan.request is self.roots['request'] and self.inputs.plan.binding is self.roots['binding'],
            'GUARDED_ENTRY_ORIGINAL_REQUEST_CHANGED')
        _require(startup._sha(transport.executor._canonical(transport.executor._grid_identity(self.roots['grid'])))
            ==self.inputs.plan.request.context.grid_sha256,'ENTRY_DECLARED_GRID_BYTE_IDENTITY_CHANGED')


def _rehydrate_worker_entry(entry,*,np,adapter,grid,params,numerics,modules,source_root,byte_meter=None):
    """Private offline data preparation only; no backend construction/dispatch.

    Grid/config objects are supplied, never generated or defaulted here. A
    declared byte identity does not qualify a real frozen scientific grid.
    """
    with transport._scope(byte_meter):
        _check_entry(entry,byte_meter=byte_meter)
        _require(type(modules) is dict and set(modules)==set(transport.executor.SOURCE_ROLES)
            and modules['adapter'] is adapter,'ENTRY_REHYDRATION_ADAPTER_MUST_BE_GUARDED_SOURCE_ROLE')
        inputs=transport.decode_worker_input_transport(entry.transport_raw,expected_sha256=entry.transport_sha256,np=np,adapter=adapter,byte_meter=byte_meter)
        roots=dict(request=inputs.plan.request,grid=grid,params=params,numerics=numerics,
            modules=modules,np=np,binding=inputs.plan.binding)
        digest=startup._sha(transport.executor._canonical(transport.executor._grid_identity(grid)))
        _require(digest==inputs.plan.request.context.grid_sha256,'ENTRY_DECLARED_GRID_BYTE_IDENTITY_CHANGED')
        source=guards.VerifiedSourceBytes.capture(source_root,inputs.plan.binding.consumer_manifest,
            startup._sha(inputs.plan.binding.consumer_manifest))
        state=guards.ExternalStateGuard.capture(**roots)
        receipt=startup._canonical(dict(scope='DORMANT_WORKER_LOCAL_REHYDRATION_AND_BOUNDARY_GUARDS_NOT_RUNTIME_ADMISSION',
            startup_sha256=entry.startup_sha256,transport_sha256=entry.transport_sha256,
            worker_local_objects_rebuilt=True,declared_grid_bytes_match=True,actual_grid_qualified=False,
            original_packet_interpreted=False,actual_worker_program_qualified=False,actual_OS_backend_qualified=False,
            complete_byte_accounting=False,**dict.fromkeys(startup.counters.FALSE_FLAGS,False)))
        result=object.__new__(RehydratedWorkerEntry)
        values=dict(declaration=entry,inputs=inputs,roots=roots,source_guard=source,state_guard=state,receipt_json=receipt,
            _references=(entry,inputs,roots,source,state))
        for k,v in values.items():object.__setattr__(result,k,v)
        result.check();return result


def guarded_entry_samples(entry,sample_provider):
    """Check worker-local source/objects before a caller-supplied replay sample."""
    _require(type(entry) is RehydratedWorkerEntry and callable(sample_provider),'EXACT_ENTRY_AND_EXPLICIT_SAMPLES_REQUIRED')
    def sample():
        entry.check();return sample_provider()
    return sample


def meter_worker_entry_guards(entry,byte_meter):
    """Recapture explicit guards after a declared counter exists; no dispatch.

    Input codecs can be metered separately; initial guards and unrelated metadata remain unmetered.
    The returned entry retains the same plan, request, inputs and roots.
    """
    _require(type(entry) is RehydratedWorkerEntry and type(byte_meter) is accounting.ArtifactByteMeter,
        'EXACT_ENTRY_AND_ARTIFACT_BYTE_METER_REQUIRED')
    byte_meter._check();plan=entry.inputs.plan;identity=byte_meter.identity
    _require(identity.context_id==plan.request.context.context_id and identity.origin_index==plan.request.origin_index
        and identity.execution_sha256==plan.execution_sha256 and identity.binding_sha256==plan.binding.binding_sha256
        and identity.source_manifest_sha256==startup._sha(plan.source_plan)
        and identity.grid_sha256==plan.request.context.grid_sha256,'ENTRY_GUARD_METER_RECORD_CHANGED')
    entry.check()
    with byte_meter.guard():
        source=guards.VerifiedSourceBytes.capture(entry.source_guard.root,plan.binding.consumer_manifest,
            startup._sha(plan.binding.consumer_manifest),byte_meter=byte_meter)
        state=guards.ExternalStateGuard.capture(**entry.roots,byte_meter=byte_meter)
        receipt=startup._canonical(dict(scope='METERED_EXTERNAL_WORKER_GUARDS_NOT_RUNTIME_ADMISSION',
            initial_rehydration_and_initial_guards_metered=False,selected_source_and_array_guards_metered=True,
            startup_sha256=entry.declaration.startup_sha256,transport_sha256=entry.declaration.transport_sha256,
            complete_byte_accounting=False,actual_grid_qualified=False,actual_OS_backend_qualified=False,
            **dict.fromkeys(startup.counters.FALSE_FLAGS,False)))
        result=object.__new__(RehydratedWorkerEntry)
        values=dict(declaration=entry.declaration,inputs=entry.inputs,roots=entry.roots,source_guard=source,state_guard=state,
            receipt_json=receipt,_references=(entry.declaration,entry.inputs,entry.roots,source,state))
        for k,v in values.items():object.__setattr__(result,k,v)
        result.check();return result
