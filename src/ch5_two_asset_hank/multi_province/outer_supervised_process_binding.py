"""Bind a borrowed Job/process sampler to one declared counter context.

Only offline query substitutes are qualified in this slice. This code neither
creates/assigns Job limits nor launches, waits for, terminates or cleans up a
worker. Query readback and boundary samples are not continuous OS enforcement.
"""
import ctypes
from ctypes import wintypes as w
from dataclasses import dataclass, field
import json
import os

from . import outer_process_telemetry as telemetry
from .temp31_toy_supervisor import _Extended

counters = telemetry.counters
JOB_FLAGS = 0x2108  # Active-process limit, process commit limit, kill on close.


def _require(ok, code):
    if not ok: raise ValueError(code)


class _Accounting(ctypes.Structure):
    _fields_ = [(name, ctypes.c_longlong) for name in ('TotalUserTime', 'TotalKernelTime',
        'ThisPeriodTotalUserTime', 'ThisPeriodTotalKernelTime')] + [(name, w.DWORD) for name in
        ('TotalPageFaultCount', 'TotalProcesses', 'ActiveProcesses', 'TotalTerminatedProcesses')]


@dataclass(frozen=True)
class JobObservation:
    member: bool
    limit_flags: int
    active_process_limit: int
    process_memory_limit: int
    total_processes: int
    active_processes: int
    terminated_processes: int


class _WindowsJobReader:
    def __init__(self): self._kernel = None

    def __call__(self, job_handle, process_handle):
        _require(os.name == 'nt', 'WINDOWS_JOB_QUERY_REQUIRED')
        if self._kernel is None:
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.IsProcessInJob.argtypes = [w.HANDLE, w.HANDLE, ctypes.POINTER(w.BOOL)]
            kernel.IsProcessInJob.restype = w.BOOL
            kernel.QueryInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int,
                ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
            kernel.QueryInformationJobObject.restype = w.BOOL
            self._kernel = kernel
        def checked(value):
            if not value: raise OSError(ctypes.get_last_error(), 'JOB_QUERY_FAILED')
        kernel = self._kernel; member = w.BOOL()
        checked(kernel.IsProcessInJob(process_handle, job_handle, ctypes.byref(member)))
        limits = _Extended(); account = _Accounting()
        checked(kernel.QueryInformationJobObject(job_handle, 9, ctypes.byref(limits), ctypes.sizeof(limits), None))
        checked(kernel.QueryInformationJobObject(job_handle, 1, ctypes.byref(account), ctypes.sizeof(account), None))
        return JobObservation(bool(member.value), int(limits.BasicLimitInformation.LimitFlags),
            int(limits.BasicLimitInformation.ActiveProcessLimit), int(limits.ProcessMemoryLimit),
            int(account.TotalProcesses), int(account.ActiveProcesses), int(account.TotalTerminatedProcesses))


def _key(counter, identity, sampler, job_handle):
    return counters._canonical(dict(identity=json.loads(counters._identity_bytes(identity)),
        counter_seed_sha256=counter._seed, declared_limits=dict(counter._limits), job_handle=job_handle,
        sampler_binding_sha256=counters._sha(telemetry._binding(sampler.identity, sampler.process_handle,
            sampler.expected_process_id, sampler.expected_creation_time_100ns, sampler.started_ns))))


@dataclass
class _BindingState:
    counter: object
    identity: object
    identity_json: bytes
    sampler: object
    job_reader: object
    binding_json: bytes
    status: str = 'PREPARED'
    failure: object = None
    samples: int = 0
    last_job_json: object = None


@dataclass(frozen=True)
class SupervisedProcessSnapshot:
    status: str
    failure: object
    sample_count: int
    receipt_json: bytes
    counter_snapshot: object
    sampler_snapshot: object


@dataclass(frozen=True, init=False)
class SupervisedProcessBinding:
    counter: object
    identity: object
    sampler: object
    job_handle: int
    _job_reader: object
    _state: _BindingState = field(repr=False)

    def __init__(self, *_args, **_kwargs): raise ValueError('SUPERVISED_PROCESS_BINDING_FACTORY_REQUIRED')
    @property
    def status(self): return self._state.status
    @property
    def failure(self): return self._state.failure

    def _check(self):
        a = self._state; ledger = a.counter
        _require(self.counter is ledger and self.identity is a.identity and self.sampler is a.sampler
                 and self._job_reader is a.job_reader, 'SUPERVISED_PROCESS_OBJECT_CHANGED')
        _require(ledger._identity is a.identity and counters._identity_bytes(a.identity) == a.identity_json
                 and getattr(ledger, '_supervised_process_owner', None) is self
                 and getattr(a.sampler._state, '_supervised_counter_owner', None) is self,
                 'SUPERVISED_PROCESS_COUNTER_IDENTITY_CHANGED')
        _require(ledger._status == 'OPEN' and ledger._active
                 and ledger._entries[ledger._active[0]]['operation'] == 'worker', 'ACTIVE_COUNTER_WORKER_REQUIRED')
        _require(a.sampler.identity is a.identity and a.sampler.status != 'STOPPED'
                 and _key(ledger, a.identity, a.sampler, self.job_handle) == a.binding_json,
                 'SUPERVISED_PROCESS_PINS_CHANGED')

    def _terminal(self, error):
        a = self._state
        if a.status != 'STOPPED':
            a.status = 'STOPPED'; a.failure = type(error).__name__+':'+str(error)
        if a.counter._status == 'OPEN':
            try: a.counter._stop(a.failure)
            except counters.CounterReplayStopped: pass

    def __call__(self):
        a = self._state
        _require(a.status != 'STOPPED', 'SUPERVISED_PROCESS_BINDING_TERMINAL:'+str(a.failure))
        try:
            self._check()
            observed = self._job_reader(self.job_handle, a.sampler.process_handle)
            _require(type(observed) is JobObservation and type(observed.member) is bool
                     and all(type(getattr(observed, k)) is int for k in JobObservation.__dataclass_fields__ if k != 'member'),
                     'EXACT_JOB_OBSERVATION_REQUIRED')
            _require(observed.member and observed.limit_flags == JOB_FLAGS
                     and observed.active_process_limit == 1
                     and observed.process_memory_limit == a.counter._limits['process_commit_bytes'],
                     'JOB_MEMBERSHIP_OR_LIMITS_CHANGED')
            _require(observed.total_processes == observed.active_processes == 1
                     and observed.terminated_processes == 0, 'UNIQUE_LIVE_JOB_PROCESS_REQUIRED')
            sample = a.sampler()
            self._check()
            a.counter.observe(identity=a.identity, sample=sample)
            a.last_job_json = counters._canonical(observed.__dict__)
            a.samples += 1; a.status = 'SAMPLING'
            return sample
        except Exception as error:
            self._terminal(error); raise

    def snapshot(self):
        a = self._state; counter = a.counter.snapshot(); sampler = a.sampler.snapshot()
        raw = counters._canonical(dict(scope='SUPERVISED_PROCESS_BINDING_OFFLINE_PREPARATION',
            status=a.status, failure=a.failure, sample_count=a.samples,
            binding_sha256=counters._sha(a.binding_json), counter_head_sha256=counter.last_event_sha256,
            sampler_receipt_sha256=counters._sha(sampler.receipt_json),
            last_job_observation_sha256=counters._sha(a.last_job_json) if a.last_job_json is not None else None,
            actual_OS_backend_qualified=False, OS_limit_enforcement=False, continuous_monitoring=False,
            job_limits_set_by_this_interface=False, worker_lifecycle_completed=False,
            **dict.fromkeys(counters.FALSE_FLAGS, False)))
        return SupervisedProcessSnapshot(a.status, a.failure, a.samples, raw, counter, sampler)


def _prepare_supervised_process_binding(counter, identity, sampler, *, job_handle, _job_reader):
    identity_json = counters._identity_bytes(identity)
    _require(type(counter) is counters._CounterReplay and counter._identity is identity
             and counter._identity_json == identity_json, 'SAME_COUNTER_IDENTITY_OBJECT_REQUIRED')
    _require(counter._status == 'OPEN' and len(counter._active) == 1
             and counter._entries[counter._active[0]]['operation'] == 'worker', 'OPEN_ROOT_WORKER_SEGMENT_REQUIRED')
    _require(counter._limits['workers'] == 1 and counter._limits['process_commit_bytes'] > 0
             and counter._limits['wall_clock_seconds'] > 0, 'EXPLICIT_SINGLE_WORKER_POSITIVE_LIMITS_REQUIRED')
    _require(type(sampler) is telemetry.ProcessTelemetry and sampler.identity is identity
             and sampler.status == 'PREPARED', 'UNUSED_SAME_IDENTITY_PROCESS_SAMPLER_REQUIRED')
    _require(type(job_handle) is int and 0 < job_handle < (1 << (ctypes.sizeof(w.HANDLE)*8))-1
             and job_handle != sampler.process_handle, 'EXPLICIT_BORROWED_JOB_HANDLE_REQUIRED')
    _require(callable(_job_reader), 'EXPLICIT_JOB_QUERY_REQUIRED')
    _require(getattr(counter, '_supervised_process_owner', None) is None
             and getattr(sampler._state, '_supervised_counter_owner', None) is None, 'SUPERVISED_PROCESS_ALREADY_BOUND')
    binding = _key(counter, identity, sampler, job_handle)
    result = object.__new__(SupervisedProcessBinding)
    state = _BindingState(counter, identity, identity_json, sampler, _job_reader, binding)
    for key, value in dict(counter=counter, identity=identity, sampler=sampler, job_handle=job_handle,
            _job_reader=_job_reader, _state=state).items(): object.__setattr__(result, key, value)
    counter._supervised_process_owner = result; sampler._state._supervised_counter_owner = result
    return result


def prepare_supervised_process_binding(counter, identity, sampler, *, job_handle):
    """Bind already declared objects only; no query, claim, launch or sample."""
    return _prepare_supervised_process_binding(counter, identity, sampler,
        job_handle=job_handle, _job_reader=_WindowsJobReader())


def execute_supervised_process_binding(binding):
    _require(type(binding) is SupervisedProcessBinding, 'EXACT_SUPERVISED_PROCESS_BINDING_REQUIRED')
    raise ValueError('SUPERVISED_PROCESS_RUNTIME_NOT_ADMITTED')
