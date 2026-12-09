"""Reconstruct one worker-local contract/core from checked saved bytes.

The public/standalone entries refuse. Private composition is tested with toy
handoffs and opaque backends only; no process authentication or OS protection
is inferred from matching bytes, and the frozen HA implementation is unchanged.
"""


def main(argv=None):
    raise ValueError('FIRST_RETURN_SESSION_RUNTIME_NOT_ADMITTED')


if __name__=='__main__':main()

from dataclasses import dataclass,field
from pathlib import Path

from . import outer_dormant_worker_entry as entries
from . import outer_first_return_bootstrap as bootstrap
from . import outer_first_return_worker_driver as drivers

attempts=drivers.attempts
budgets=drivers.budgets
_require=attempts._require


@dataclass(frozen=True,init=False)
class FirstReturnWorkerSession:
    worker_entry: object
    contract: object
    output_budget: object
    _state: dict=field(repr=False)

    def __init__(self,*args,**kwargs):raise ValueError('FIRST_RETURN_SESSION_FACTORY_REQUIRED')

    def check(self):
        a=self._state
        _require(all(x is y for x,y in zip((self.worker_entry,self.contract,self.output_budget),a['refs'])),
            'FIRST_RETURN_SESSION_OBJECT_CHANGED')
        self.worker_entry.check();self.contract.check();self.output_budget.check()
        _require(self.worker_entry.inputs.plan is self.contract.plan
            and self.contract.contract_json==a['contract_raw']
            and self.output_budget.allocation_raw==self.contract._state['output_allocation_raw'],
            'FIRST_RETURN_SESSION_RECORD_CHANGED')
        if a['module_guard'] is not None:
            _require(a['module_guard'] is a['module_guard_reference']
                and all(x is y for x,y in zip(drivers.roots.phases._method_key(a['module_guard']),a['module_guard_key'])),
                'SESSION_MODULE_GUARD_CHANGED')
            a['module_guard']()

    def snapshot(self):
        a=self._state
        return dict(schema='CH5_FIRST_RETURN_WORKER_LOCAL_SESSION_V1',status=a['status'],failure=a['failure'],
            contract_sha256=attempts._sha(a['contract_raw']),worker_local_reconstruction=True,
            module_boundary_guard_attached=a['module_guard'] is not None,
            parent_authenticated=False,actual_source_module_binding_qualified=False,
            actual_environment_qualified=False,actual_process_protection_verified=False,
            **dict.fromkeys(attempts.FLAGS,False))


def prepare_first_return_worker_session(worker_entry,*,contract_raw,expected_contract_sha256,
        policy_raw,worker_declaration_raw,capsule_raw,allocation_raw,output_target_identity_raw):
    """No output/claim creation or counter attempt; no budget/identity defaults.

    The entry already owns the original worker-local request, grid/config and
    boundary guards. This factory reuses that plan and rebuilds the remaining
    local objects, requiring exact reproduction of the externally pinned parent
    contract. It does not load modules or qualify an actual Python environment.
    """
    _require(type(contract_raw) is bytes and 0<len(contract_raw)<=16384
        and attempts.policy._digest(expected_contract_sha256)
        and attempts._sha(contract_raw)==expected_contract_sha256,'SESSION_EXTERNAL_CONTRACT_PIN_CHANGED')
    _require(type(worker_entry) is entries.RehydratedWorkerEntry,'EXACT_REHYDRATED_SESSION_ENTRY_REQUIRED')
    worker_entry.check();plan=worker_entry.inputs.plan;d=attempts._json(contract_raw)
    _require(type(d) is dict and d.get('schema')=='CH5_FIRST_RETURN_ATTEMPT_CONTRACT_V1'
        and attempts.policy._digest(d.get('output_allocation_sha256')),'EXACT_ALLOCATED_SESSION_CONTRACT_REQUIRED')
    allocation=budgets._decode(allocation_raw,d['output_allocation_sha256'])
    _require(allocation['schema']==budgets.BOOTSTRAP_SCHEMA,'SESSION_PREPAID_BOOTSTRAP_REQUIRED')
    declaration=attempts._json(worker_declaration_raw)
    _require(declaration.get('schema')==bootstrap.DECLARATION_SCHEMA,'SESSION_BOOTSTRAP_DECLARATION_REQUIRED')
    origin=Path(allocation['roles']['origin']['path'])
    target=attempts.outputs.prepare_origin_output_target(plan,output_root=origin.parent,
        artifact_name=origin.name,expected_execution_sha256=plan.execution_sha256,
        retained_identity_raw=output_target_identity_raw,expected_identity_sha256=d['output_target_sha256'])
    identity=attempts.policy.counters.CounterIdentity(**d['counter_identity'])
    contract=attempts.prepare_first_return_attempt_contract(plan,identity,policy_raw=policy_raw,
        expected_policy_sha256=d['policy_sha256'],original_packet=worker_entry.inputs.original_packet,
        limits=d['limits'],event_limit=d['event_limit'],cleanup_wait_ms=d['cleanup_wait_ms'],
        ledger_root=Path(d['ledger_root']),expected_ledger_anchor_sha256=d['ledger_anchor_sha256'],
        worker_declaration_raw=worker_declaration_raw,capsule_raw=capsule_raw,output_target=target,
        output_allocation_raw=allocation_raw,expected_output_allocation_sha256=d['output_allocation_sha256'])
    _require(contract.contract_json==contract_raw,'SESSION_RECONSTRUCTED_CONTRACT_CHANGED')
    budget=budgets.prepare_first_return_output_budget(allocation_raw,expected_sha256=d['output_allocation_sha256'],actor='worker')
    result=object.__new__(FirstReturnWorkerSession)
    for k,v in dict(worker_entry=worker_entry,contract=contract,output_budget=budget,
            _state=dict(refs=(worker_entry,contract,budget),contract_raw=contract_raw,status='PREPARED',
                failure=None,driver=None,sample_provider=None,sample_key=None,
                module_guard=None,module_guard_reference=None,module_guard_key=None)).items():object.__setattr__(result,k,v)
    result.check();return result


def execute_first_return_worker_session(session):
    _require(type(session) is FirstReturnWorkerSession,'EXACT_FIRST_RETURN_SESSION_REQUIRED')
    raise ValueError('FIRST_RETURN_SESSION_RUNTIME_NOT_ADMITTED')


def _bind_first_return_session_module_guard(session,guard):
    """Private boundary callback; the bundle owner checks exact role objects.

    This callback does not authenticate a process or admit scientific execution.
    It must be bound while prepared, before any bootstrap handoff or phase.
    """
    _require(type(session) is FirstReturnWorkerSession and session._state['status']=='PREPARED'
        and session._state['module_guard'] is None and callable(guard),'UNUSED_PREPARED_SESSION_MODULE_GUARD_REQUIRED')
    session.check();guard()
    session._state.update(module_guard=guard,module_guard_reference=guard,
        module_guard_key=drivers.roots.phases._method_key(guard))
    return session.snapshot()


def _adopt_first_return_worker_session(session,handoff,*,expected_context_sha256,sample_provider):
    """Private bootstrap seam; preserve consumed state and stop on any failure."""
    _require(type(session) is FirstReturnWorkerSession and session._state['status']=='PREPARED',
        'UNUSED_FIRST_RETURN_SESSION_REQUIRED')
    a=session._state;a['status']='HANDOFF_ATTEMPTED'
    try:
        session.check();c=session.contract
        _require(callable(sample_provider),'EXPLICIT_SESSION_SAMPLES_REQUIRED')
        bootstrap._adopt_first_return_bootstrap_handoff(c,handoff,session.output_budget,
            expected_context_sha256=expected_context_sha256)
        c.counter.attempt('worker',identity=c.identity,sample=sample_provider())
        roots=drivers.roots
        phase=roots.phases.prepare_worker_phase_binding(c.counter,c.identity,c.plan.request,
            expected_execution_sha256=c.identity.execution_sha256,
            expected_source_manifest_sha256=c.identity.source_manifest_sha256)
        returned=roots.prepare_worker_return_binding(phase,c.output_target)
        driver=drivers.prepare_first_return_worker_driver(c,returned,session.worker_entry,session.output_budget)
        a.update(status='READY_NOT_RUNTIME_ADMITTED',driver=driver,sample_provider=sample_provider,
            sample_key=roots.phases._method_key(sample_provider))
        return session.snapshot()
    except BaseException as error:
        a.update(status='STOPPED',failure=type(error).__name__+':'+str(error));raise


def _execute_first_return_worker_session(session,*,_backend=None):
    """Private one-shot composition; public admission and real OS stay closed."""
    _require(type(session) is FirstReturnWorkerSession and session._state['status']=='READY_NOT_RUNTIME_ADMITTED',
        'READY_UNUSED_FIRST_RETURN_SESSION_REQUIRED')
    a=session._state;a['status']='ATTEMPTED'
    try:
        session.check()
        def sample():
            _require(all(x is y for x,y in zip(drivers.roots.phases._method_key(a['sample_provider']),a['sample_key'])),
                'SESSION_SAMPLE_PROVIDER_CHANGED')
            session.check();return a['sample_provider']()
        result=drivers._execute_first_return_worker_driver(a['driver'],sample_provider=sample,_backend=_backend)
        a['status']='ROOT_OUTPUT_RETURNED_NOT_RUNTIME_ACCEPTED';return result
    except BaseException as error:
        a.update(status='STOPPED',failure=type(error).__name__+':'+str(error));raise
