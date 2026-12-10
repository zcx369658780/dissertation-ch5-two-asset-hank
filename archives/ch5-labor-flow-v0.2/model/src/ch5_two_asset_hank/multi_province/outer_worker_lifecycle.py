"""Dormant one-attempt lifecycle driver, tested only with injected transport.

There is no production process-creation/termination backend here. The public
entry refuses, and a reported exit never validates a scientific worker return.
Transport must register acquired handles before any later fallible operation.
"""
from dataclasses import dataclass, field
import json

from . import outer_supervised_process_binding as jobs

counters = jobs.counters
telemetry = jobs.telemetry
METHODS = ('now_ns', 'create_job', 'set_job_limits', 'query_job_setup', 'create_suspended',
    'assign_process', 'read_job', 'read_process', 'resume_thread', 'wait_process',
    'exit_code', 'terminate_job', 'terminate_process', 'job_active_processes', 'close_handle')


def _require(ok, code):
    if not ok: raise ValueError(code)


def _handle(value):
    return type(value) is int and 0 < value < (1 << (jobs.ctypes.sizeof(jobs.w.HANDLE)*8))-1


@dataclass(frozen=True)
class JobSetupObservation:
    limit_flags: int
    active_process_limit: int
    process_memory_limit: int
    total_processes: int
    active_processes: int


@dataclass
class _Resources:
    job_handle: object = None
    process_handle: object = None
    thread_handle: object = None
    process_id: object = None
    creation_time_100ns: object = None
    created_suspended: bool = False


@dataclass
class _Attempt:
    key_json: bytes
    status: str = 'PREPARED'
    started_ns: object = None
    last_ns: object = None
    assigned: bool = False
    resumed: bool = False
    failure: object = None
    binding: object = None
    resources: _Resources = field(default_factory=_Resources)


def _key(counter, identity, worker_sha, cleanup_ms):
    return counters._canonical(dict(identity=json.loads(counters._identity_bytes(identity)),
        counter_seed_sha256=counter._seed, declared_limits=dict(counter._limits),
        worker_declaration_sha256=worker_sha, cleanup_wait_ms=cleanup_ms))


@dataclass(frozen=True, init=False)
class PreparedWorkerLifecycle:
    counter: object
    identity: object
    worker_declaration_sha256: str
    cleanup_wait_ms: int
    _attempt: _Attempt = field(repr=False)

    def __init__(self, *_args, **_kwargs): raise ValueError('WORKER_LIFECYCLE_FACTORY_REQUIRED')
    @property
    def status(self): return self._attempt.status
    @property
    def binding(self): return self._attempt.binding


@dataclass(frozen=True)
class WorkerLifecycleSnapshot:
    outcome: str
    cleanup_verified: bool
    receipt_json: bytes
    counter_snapshot: object


def prepare_worker_lifecycle(counter, identity, *, worker_declaration_sha256, cleanup_wait_ms):
    identity_json = counters._identity_bytes(identity)
    _require(type(counter) is counters._CounterReplay and counter._identity is identity
             and counter._identity_json == identity_json, 'SAME_COUNTER_IDENTITY_OBJECT_REQUIRED')
    _require(counter._status == 'OPEN' and len(counter._active) == 1 and counter._phase_index == 0
             and counter._entries[counter._active[0]]['operation'] == 'worker'
             and counter._requested['module_import'] == 0, 'UNUSED_ROOT_WORKER_SEGMENT_REQUIRED')
    _require(counter._limits['workers'] == 1 and counter._limits['process_commit_bytes'] > 0
             and counter._limits['wall_clock_seconds'] > 0, 'EXPLICIT_SINGLE_WORKER_LIMITS_REQUIRED')
    _require(type(worker_declaration_sha256) is str
             and worker_declaration_sha256 == identity.worker_claim_sha256, 'EXACT_WORKER_DECLARATION_PIN_REQUIRED')
    _require(type(cleanup_wait_ms) is int and 0 < cleanup_wait_ms < 0xFFFFFFFF, 'EXPLICIT_FINITE_CLEANUP_WAIT_REQUIRED')
    _require(getattr(counter, '_worker_lifecycle_owner', None) is None
             and getattr(counter, '_supervised_process_owner', None) is None, 'WORKER_LIFECYCLE_ALREADY_BOUND')
    plan = object.__new__(PreparedWorkerLifecycle)
    attempt = _Attempt(_key(counter, identity, worker_declaration_sha256, cleanup_wait_ms))
    for k, v in dict(counter=counter, identity=identity, worker_declaration_sha256=worker_declaration_sha256,
            cleanup_wait_ms=cleanup_wait_ms, _attempt=attempt).items(): object.__setattr__(plan, k, v)
    counter._worker_lifecycle_owner = plan
    return plan


def execute_worker_lifecycle(plan):
    _require(type(plan) is PreparedWorkerLifecycle, 'EXACT_WORKER_LIFECYCLE_REQUIRED')
    raise ValueError('WORKER_LIFECYCLE_RUNTIME_NOT_ADMITTED')


def _check(plan):
    _require(plan.counter._identity is plan.identity and plan.counter._status == 'OPEN'
             and getattr(plan.counter, '_worker_lifecycle_owner', None) is plan
             and _key(plan.counter, plan.identity, plan.worker_declaration_sha256, plan.cleanup_wait_ms)
             == plan._attempt.key_json, 'WORKER_LIFECYCLE_PINS_CHANGED')


def _tick(plan, backend):
    a = plan._attempt; now = backend.now_ns()
    _require(type(now) is int and now >= 0 and (a.last_ns is None or now >= a.last_ns), 'INVALID_LIFECYCLE_CLOCK')
    a.last_ns = now
    if a.started_ns is None: a.started_ns = now
    return now-a.started_ns


def _cleanup(plan, backend):
    """Best effort for every registered handle; each failure is retained."""
    a = plan._attempt; r = a.resources; errors = []; terminated_job = False
    def call(name, *args):
        try: return getattr(backend, name)(*args)
        except BaseException as error:
            errors.append(name+':'+type(error).__name__+':'+str(error)); return None
    exited = not _handle(r.process_handle)
    if _handle(r.process_handle):
        exited = call('wait_process', r.process_handle, 0) == 'EXITED'
        if not exited:
            name, target = ('terminate_job', r.job_handle) if a.assigned else ('terminate_process', r.process_handle)
            terminated_job = name == 'terminate_job'
            if call(name, target, 125) is not True: errors.append('TERMINATION_REQUEST_FAILED')
            exited = call('wait_process', r.process_handle, plan.cleanup_wait_ms) == 'EXITED'
        if not exited: errors.append('PROCESS_EXIT_UNCONFIRMED')
    if _handle(r.job_handle):
        active = call('job_active_processes', r.job_handle)
        if type(active) is not int or active != 0:
            if not terminated_job:
                if call('terminate_job', r.job_handle, 125) is not True: errors.append('JOB_TERMINATION_REQUEST_FAILED')
                active = call('job_active_processes', r.job_handle)
            if type(active) is not int or active != 0: errors.append('JOB_EMPTY_UNCONFIRMED')
    closed = set()
    for handle in (r.thread_handle, r.process_handle, r.job_handle):
        if handle is None: continue
        if not _handle(handle): errors.append('INVALID_REGISTERED_HANDLE'); continue
        if handle in closed: errors.append('DUPLICATE_REGISTERED_HANDLE'); continue
        closed.add(handle)
        if call('close_handle', handle) is not True: errors.append('HANDLE_CLOSE_FAILED:'+str(handle))
    return not errors and exited, tuple(errors)


def _execute_worker_lifecycle(plan, *, _backend,output_budget=None):
    """Private fake-transport driver; no default/native/scientific backend."""
    _require(type(plan) is PreparedWorkerLifecycle and plan.status == 'PREPARED', 'WORKER_LIFECYCLE_ALREADY_CONSUMED')
    a = plan._attempt; a.status = 'ATTEMPTED'; r = a.resources
    outcome = 'EXECUTION_STOP'; exit_code = None; wait_ms = None; output_budget_ready=False
    def log(event,**values):
        if output_budget is not None:output_budget.event('supervisor_log',dict(event=event,**values))
    try:
        _check(plan)
        if output_budget is not None:
            from .outer_first_return_output_budget import FirstReturnOutputBudget
            _require(type(output_budget) is FirstReturnOutputBudget and output_budget.actor=='parent'
                and output_budget.check()['execution_sha256']==plan.identity.execution_sha256,
                'EXACT_PARENT_LIFECYCLE_OUTPUT_BUDGET_REQUIRED')
            output_budget_ready=True
            log('PREPARE')
        _require(all(callable(getattr(_backend, name, None)) for name in METHODS), 'EXPLICIT_COMPLETE_LIFECYCLE_TRANSPORT_REQUIRED')
        _tick(plan, _backend)
        _backend.create_job(r); _require(_handle(r.job_handle), 'REGISTERED_JOB_HANDLE_REQUIRED')
        _require(_backend.set_job_limits(r.job_handle, jobs.JOB_FLAGS, 1,
            plan.counter._limits['process_commit_bytes']) is True, 'JOB_LIMIT_SETTING_FAILED')
        setup = _backend.query_job_setup(r.job_handle)
        _require(type(setup) is JobSetupObservation
                 and all(type(getattr(setup, n)) is int for n in JobSetupObservation.__dataclass_fields__)
                 and setup.limit_flags == jobs.JOB_FLAGS and setup.active_process_limit == 1
                 and setup.process_memory_limit == plan.counter._limits['process_commit_bytes']
                 and setup.total_processes == setup.active_processes == 0, 'FRESH_JOB_LIMIT_READBACK_FAILED')
        log('JOB_PROTECTED')
        _check(plan)
        _require(_tick(plan, _backend) < plan.counter._limits['wall_clock_seconds']*1_000_000_000,
                 'PRE_CREATION_WALL_DEADLINE')
        _backend.create_suspended(r, plan.worker_declaration_sha256)
        _require(all(_handle(v) for v in (r.job_handle, r.process_handle, r.thread_handle))
                 and len({r.job_handle, r.process_handle, r.thread_handle}) == 3
                 and r.created_suspended is True, 'REGISTERED_DISTINCT_SUSPENDED_PROCESS_HANDLES_REQUIRED')
        _require(_backend.assign_process(r.job_handle, r.process_handle) is True, 'JOB_ASSIGNMENT_FAILED')
        a.assigned = True
        sampler = telemetry._prepare_process_telemetry(plan.identity, process_handle=r.process_handle,
            expected_process_id=r.process_id, expected_creation_time_100ns=r.creation_time_100ns,
            started_ns=a.started_ns, _reader=_backend.read_process, _clock_ns=_backend.now_ns)
        a.binding = jobs._prepare_supervised_process_binding(plan.counter, plan.identity, sampler,
            job_handle=r.job_handle, _job_reader=_backend.read_job)
        a.binding()
        log('ASSIGNED_SUSPENDED')  # No output I/O between ResumeThread and bounded wait/cleanup.
        _check(plan)
        remaining = plan.counter._limits['wall_clock_seconds']*1_000_000_000-_tick(plan, _backend)
        _require(remaining > 0, 'PRE_RESUME_WALL_DEADLINE')
        previous = _backend.resume_thread(r.thread_handle)
        a.resumed = type(previous) is int and previous != 0xFFFFFFFF
        _require(type(previous) is int and previous == 1, 'RESUME_STATE_UNKNOWN')
        remaining = plan.counter._limits['wall_clock_seconds']*1_000_000_000-_tick(plan, _backend)
        wait_ms = max(0, remaining//1_000_000)  # Floor; never extend the remaining deadline.
        wait = _backend.wait_process(r.process_handle, wait_ms)
        elapsed = _tick(plan, _backend)
        if wait == 'TIMEOUT' or elapsed > plan.counter._limits['wall_clock_seconds']*1_000_000_000:
            outcome = 'TIMEOUT_STOP'; raise TimeoutError('LIFECYCLE_WALL_DEADLINE')
        _require(wait == 'EXITED', 'WORKER_WAIT_STATE_UNKNOWN')
        exit_code = _backend.exit_code(r.process_handle)
        _require(type(exit_code) is int and 0 <= exit_code < 1 << 32, 'INVALID_WORKER_EXIT_CODE')
        _require(exit_code == 0, 'WORKER_EXIT_NONZERO')
        outcome = 'EXIT_REPORTED_UNVALIDATED'
    except BaseException as error:
        if a.failure is None: a.failure = type(error).__name__+':'+str(error)
    finally:
        if plan.counter._status == 'OPEN':
            try: plan.counter._stop(a.failure or 'LIFECYCLE_EXIT_WITHOUT_SCIENTIFIC_RETURN')
            except counters.CounterReplayStopped: pass
        cleanup, cleanup_errors = _cleanup(plan, _backend)
        if not cleanup: outcome = 'CLEANUP_UNCONFIRMED_STOP'
        if output_budget_ready and output_budget._state['status']=='OPEN':
            try:log('CLEANUP',verified=cleanup,outcome=outcome)
            except BaseException as error:
                if a.failure is None:a.failure=type(error).__name__+':'+str(error)
                outcome='OUTPUT_EVIDENCE_STOP'
        a.status = 'CLOSED' if outcome == 'EXIT_REPORTED_UNVALIDATED' else 'STOPPED'
    counter = plan.counter.snapshot()
    raw = counters._canonical(dict(scope='OFFLINE_WORKER_LIFECYCLE_DRIVER_NOT_RUNTIME_ADMISSION',
        outcome=outcome, status=a.status, failure=a.failure, cleanup_verified=cleanup,
        cleanup_errors=cleanup_errors, started_ns=a.started_ns, final_clock_ns=a.last_ns,
        wait_ms=wait_ms, assigned_before_resume=a.assigned and a.resumed, exit_code=exit_code,
        declaration_sha256=counters._sha(a.key_json), counter_head_sha256=counter.last_event_sha256,
        attempts_consumed=1, automatic_retries=0,
        native_lifecycle_backend_implemented=getattr(_backend, 'native_lifecycle_backend_implemented', False) is True,
        backend_implementation_flag_is_declaration=True,
        actual_OS_backend_qualified=False, actual_worker_lifecycle_qualified=False,
        OS_limit_enforcement=False, hard_wall_deadline_enforced=False, scientific_return_validated=False,
        binding_receipt_sha256=counters._sha(a.binding.snapshot().receipt_json) if a.binding is not None else None,
        **dict.fromkeys(counters.FALSE_FLAGS, False)))
    return WorkerLifecycleSnapshot(outcome, cleanup, raw, counter)
