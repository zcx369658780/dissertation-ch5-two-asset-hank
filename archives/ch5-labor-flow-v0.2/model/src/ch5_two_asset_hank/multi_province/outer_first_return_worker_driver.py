"""One guarded worker core reuses the original HA/root/output chain.

Only the private injected-backend seam is exercised offline. The default public
entry refuses. No cross-process decision trust channel or launcher is installed
here, and a locally prepared core is not a qualified scientific worker program.
"""
from dataclasses import dataclass, field

from . import outer_first_return_attempt_contract as attempts
from . import outer_first_return_output_budget as budgets
from . import outer_worker_return_binding as roots

_require=attempts._require


@dataclass(frozen=True,init=False)
class FirstReturnWorkerDriver:
    contract: object
    return_binding: object
    worker_entry: object
    output_budget: object
    _state: dict=field(repr=False)

    def __init__(self,*args,**kwargs):raise ValueError('FIRST_RETURN_WORKER_DRIVER_FACTORY_REQUIRED')

    def check(self):
        a=self._state
        _require(all(x is y for x,y in zip((self.contract,self.return_binding,self.worker_entry,self.output_budget),a['refs'])),
            'FIRST_RETURN_WORKER_OBJECT_CHANGED')
        self.contract.check();self.return_binding._check();self.worker_entry.check();self.output_budget.check()
        _require(self.return_binding.phase_binding.counter is self.contract.counter
            and self.return_binding.phase_binding.identity is self.contract.identity
            and self.return_binding.output_target is self.contract.output_target
            and self.worker_entry.inputs.plan is self.contract.plan
            and self.worker_entry.roots['request'] is self.contract.plan.request,
            'FIRST_RETURN_WORKER_SAME_RECORD_REQUIRED')


def prepare_first_return_worker_driver(contract,return_binding,worker_entry,output_budget):
    from .outer_dormant_worker_entry import RehydratedWorkerEntry
    _require(type(contract) is attempts.FirstReturnAttemptContract
        and (contract._state['status']=='PREPARED' or (
            contract._state['status']=='SAVED_INPUTS_CONSUMED_NOT_RUNTIME_ADMISSION'
            and contract._state['worker_output_budget'] is output_budget
            and contract._state['bootstrap_handoff_sha256'] is not None))
        and type(return_binding) is roots.WorkerReturnBinding
        and type(worker_entry) is RehydratedWorkerEntry
        and type(output_budget) is budgets.FirstReturnOutputBudget and output_budget.actor=='worker'
        and contract._state['output_allocation_raw'] is not None
        and output_budget.allocation_raw==contract._state['output_allocation_raw'],
        'EXACT_PREPARED_FIRST_RETURN_WORKER_COMPONENTS_REQUIRED')
    _require(getattr(contract.counter,'_first_return_worker_driver',None) is None,'FIRST_RETURN_WORKER_ALREADY_PREPARED')
    result=object.__new__(FirstReturnWorkerDriver)
    refs=(contract,return_binding,worker_entry,output_budget)
    for k,v in dict(contract=contract,return_binding=return_binding,worker_entry=worker_entry,output_budget=output_budget,
            _state=dict(refs=refs,status='PREPARED',failure=None)).items():object.__setattr__(result,k,v)
    result.check();contract.counter._first_return_worker_driver=result;return result


def execute_first_return_worker_driver(driver):
    _require(type(driver) is FirstReturnWorkerDriver,'EXACT_FIRST_RETURN_WORKER_DRIVER_REQUIRED')
    raise ValueError('FIRST_RETURN_CROSS_PROCESS_ADMISSION_NOT_INSTALLED')


class _EntryCheckedBackend:
    def __init__(self,driver,backend):
        self.driver=driver;self.backend=backend
        self.methods={k:getattr(backend,k) for k in ('prepare','check_identity',*roots.phases.executor.PHASES)}
        self.keys={k:roots.phases._method_key(fn) for k,fn in self.methods.items()}
        for name in roots.phases.executor.PHASES:
            def call(request,*args,_name=name):
                self.check_identity();return self.methods[_name](request,*args)
            setattr(self,name,call)

    def _check_methods(self):
        _require(all(all(a is b for a,b in zip(roots.phases._method_key(getattr(self.backend,k)),key))
            for k,key in self.keys.items()),'FIRST_RETURN_BACKEND_METHOD_CHANGED')

    def prepare(self,request):
        self._check_methods();self.driver.check();self.methods['prepare'](request)

    def check_identity(self):
        self._check_methods();self.driver.check();self.methods['check_identity']()


def _execute_first_return_worker_driver(driver,*,sample_provider,_backend=None):
    """Private composition; caller-supplied opaque backend only in offline checks."""
    _require(type(driver) is FirstReturnWorkerDriver and driver._state['status']=='PREPARED',
        'UNUSED_FIRST_RETURN_WORKER_DRIVER_REQUIRED')
    a=driver._state;a['status']='ATTEMPTED'
    try:
        driver.check();c=driver.contract
        attempts.require_first_return_saved_inputs_consumed(c,c.counter,c.identity,c._state['worker_declaration_raw'])
        _require(callable(sample_provider),'EXPLICIT_FIRST_RETURN_WORKER_SAMPLES_REQUIRED')
        with budgets.capture_first_return_worker_streams(driver.output_budget):
            driver.output_budget.event('worker_log',dict(event='WORKER_ENTER'))
            if _backend is None:
                r=driver.worker_entry.roots
                _backend=attempts.policy.executor._OriginalHABackend(r['modules'],r['np'],r['grid'],r['params'],r['numerics'],
                    r['binding'],source_root=driver.worker_entry.source_guard.root,
                    expected_consumer_manifest_sha256=attempts._sha(r['binding'].consumer_manifest))
            result=roots._execute_worker_return_binding(driver.return_binding,backend=_EntryCheckedBackend(driver,_backend),
                sample_provider=sample_provider,np=driver.worker_entry.roots['np'],output_budget=driver.output_budget)
            driver.output_budget.event('worker_log',dict(event='WORKER_ROOT_OUTPUT_RETURNED'))
        a['status']='ROOT_OUTPUT_RETURNED_NOT_RUNTIME_ACCEPTED';return result
    except BaseException as error:
        a.update(status='STOPPED',failure=type(error).__name__+':'+str(error));raise
