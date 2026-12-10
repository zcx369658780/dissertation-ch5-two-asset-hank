"""Borrowed-handle Windows telemetry preparation, not worker supervision.

No process is opened, launched, resumed, terminated or closed here. Reads are
boundary samples; only an admitted supervisor can enforce OS limits. The real
Windows backend remains unqualified by this slice's injected-reader tests.
"""
import ctypes
from ctypes import wintypes as w
from dataclasses import dataclass, field
import json
import os
import time

from . import outer_counter_replay as counters


def _require(ok, code):
    if not ok: raise ValueError(code)


@dataclass(frozen=True)
class ProcessObservation:
    process_id: int
    creation_time_100ns: int
    exit_time_100ns: int
    current_commit_bytes: int
    peak_commit_bytes: int


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [('cb', w.DWORD), ('PageFaultCount', w.DWORD),
        *[(name, ctypes.c_size_t) for name in ('PeakWorkingSetSize', 'WorkingSetSize',
          'QuotaPeakPagedPoolUsage', 'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage',
          'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage')]]


class _WindowsProcessReader:
    def __init__(self): self._kernel = None

    def __call__(self, handle):
        _require(os.name == 'nt', 'WINDOWS_PROCESS_TELEMETRY_REQUIRED')
        if self._kernel is None:
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.GetProcessId.argtypes = [w.HANDLE]; kernel.GetProcessId.restype = w.DWORD
            kernel.GetProcessTimes.argtypes = [w.HANDLE, *[ctypes.POINTER(w.FILETIME)]*4]
            kernel.GetProcessTimes.restype = w.BOOL
            kernel.K32GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.POINTER(_ProcessMemoryCounters), w.DWORD]
            kernel.K32GetProcessMemoryInfo.restype = w.BOOL
            self._kernel = kernel
        kernel = self._kernel
        def checked(value):
            if not value: raise OSError(ctypes.get_last_error(), 'PROCESS_TELEMETRY_QUERY_FAILED')
            return value
        pid = int(checked(kernel.GetProcessId(handle)))
        creation, exited, kernel_time, user_time = (w.FILETIME() for _ in range(4))
        checked(kernel.GetProcessTimes(handle, ctypes.byref(creation), ctypes.byref(exited),
                                       ctypes.byref(kernel_time), ctypes.byref(user_time)))
        memory = _ProcessMemoryCounters(); memory.cb = ctypes.sizeof(memory)
        checked(kernel.K32GetProcessMemoryInfo(handle, ctypes.byref(memory), memory.cb))
        # These are commit-charge fields, not resident working-set/RSS bytes.
        return ProcessObservation(pid, (int(creation.dwHighDateTime) << 32) | int(creation.dwLowDateTime),
            (int(exited.dwHighDateTime) << 32) | int(exited.dwLowDateTime),
            int(memory.PagefileUsage), int(memory.PeakPagefileUsage))


@dataclass
class _SamplerState:
    identity: object
    identity_json: bytes
    binding_json: bytes
    reader: object
    clock: object
    backend_kind: str
    status: str = 'PREPARED'
    failure: object = None
    samples: int = 0
    elapsed_ns: object = None
    peak_commit_bytes: object = None


@dataclass(frozen=True)
class ProcessTelemetrySnapshot:
    status: str
    failure: object
    sample_count: int
    receipt_json: bytes


def _binding(identity, handle, pid, creation, started):
    return counters._canonical(dict(identity=json.loads(counters._identity_bytes(identity)),
        process_handle=handle, process_id=pid, creation_time_100ns=creation, started_ns=started))


@dataclass(frozen=True, init=False)
class ProcessTelemetry:
    identity: object
    process_handle: int
    expected_process_id: int
    expected_creation_time_100ns: int
    started_ns: int
    _reader: object
    _clock_ns: object
    _state: _SamplerState = field(repr=False)

    def __init__(self, *_args, **_kwargs): raise ValueError('PROCESS_TELEMETRY_FACTORY_REQUIRED')
    @property
    def status(self): return self._state.status
    @property
    def failure(self): return self._state.failure

    def __call__(self):
        a = self._state
        _require(a.status != 'STOPPED', 'PROCESS_TELEMETRY_TERMINAL:'+str(a.failure))
        try:
            _require(self.identity is a.identity and counters._identity_bytes(self.identity) == a.identity_json
                     and self._reader is a.reader and self._clock_ns is a.clock
                     and _binding(self.identity, self.process_handle, self.expected_process_id,
                                  self.expected_creation_time_100ns, self.started_ns) == a.binding_json,
                     'PROCESS_TELEMETRY_BINDING_CHANGED')
            observation = self._reader(self.process_handle)
            _require(type(observation) is ProcessObservation
                     and all(type(getattr(observation, name)) is int for name in ProcessObservation.__dataclass_fields__),
                     'EXACT_PROCESS_OBSERVATION_REQUIRED')
            _require(observation.process_id == self.expected_process_id
                     and observation.creation_time_100ns == self.expected_creation_time_100ns
                     and observation.exit_time_100ns == 0, 'PROCESS_IDENTITY_CHANGED_OR_EXITED')
            _require(0 <= observation.current_commit_bytes <= observation.peak_commit_bytes,
                     'INVALID_PROCESS_COMMIT_OBSERVATION')
            now = self._clock_ns()
            _require(type(now) is int and now >= self.started_ns, 'INVALID_PROCESS_TELEMETRY_CLOCK')
            elapsed = now-self.started_ns
            _require(a.elapsed_ns is None or elapsed >= a.elapsed_ns, 'PROCESS_TELEMETRY_CLOCK_REGRESSED')
            peak = max(a.peak_commit_bytes or 0, observation.peak_commit_bytes)
            sample = counters.CounterSample(elapsed, peak)
            a.elapsed_ns = elapsed; a.peak_commit_bytes = peak; a.samples += 1; a.status = 'SAMPLING'
            return sample
        except Exception as error:
            a.status = 'STOPPED'; a.failure = type(error).__name__+':'+str(error)
            raise

    def snapshot(self):
        a = self._state
        raw = counters._canonical(dict(scope='PROCESS_TELEMETRY_PREPARATION_NOT_RUNTIME_ADMISSION',
            status=a.status, failure=a.failure, sample_count=a.samples,
            binding_sha256=counters._sha(a.binding_json), backend_kind=a.backend_kind,
            elapsed_ns=a.elapsed_ns, peak_process_commit_bytes=a.peak_commit_bytes,
            borrowed_handle=True, actual_OS_backend_qualified=False, continuous_monitoring=False,
            OS_limit_enforcement=False, worker_lifecycle_completed=False, **dict.fromkeys(counters.FALSE_FLAGS, False)))
        return ProcessTelemetrySnapshot(a.status, a.failure, a.samples, raw)


def _prepare_process_telemetry(identity, *, process_handle, expected_process_id,
        expected_creation_time_100ns, started_ns, _reader, _clock_ns, _backend_kind='INJECTED_TEST_QUERY'):
    identity_json = counters._identity_bytes(identity)
    max_handle = (1 << (ctypes.sizeof(w.HANDLE)*8))-1
    _require(type(process_handle) is int and 0 < process_handle < max_handle,
             'EXPLICIT_BORROWED_PROCESS_HANDLE_REQUIRED')
    _require(type(expected_process_id) is int and 0 < expected_process_id < 1 << 32
             and type(expected_creation_time_100ns) is int and 0 < expected_creation_time_100ns < 1 << 64
             and type(started_ns) is int and started_ns >= 0, 'EXPLICIT_PROCESS_IDENTITY_AND_START_REQUIRED')
    _require(callable(_reader) and callable(_clock_ns), 'EXPLICIT_PROCESS_QUERY_AND_CLOCK_REQUIRED')
    binding = _binding(identity, process_handle, expected_process_id, expected_creation_time_100ns, started_ns)
    sampler = object.__new__(ProcessTelemetry)
    state = _SamplerState(identity, identity_json, binding, _reader, _clock_ns, _backend_kind)
    for key, value in dict(identity=identity, process_handle=process_handle, expected_process_id=expected_process_id,
            expected_creation_time_100ns=expected_creation_time_100ns, started_ns=started_ns,
            _reader=_reader, _clock_ns=_clock_ns, _state=state).items(): object.__setattr__(sampler, key, value)
    return sampler


def prepare_process_telemetry(identity, *, process_handle, expected_process_id,
        expected_creation_time_100ns, started_ns):
    """Prepare read-only sampling with an explicit supervisor-supplied start.

    No clock/Win32 read or library load occurs until the returned callable is
    sampled. The supervisor owns handle lifetime, launch admission and limits.
    """
    return _prepare_process_telemetry(identity, process_handle=process_handle,
        expected_process_id=expected_process_id, expected_creation_time_100ns=expected_creation_time_100ns,
        started_ns=started_ns, _reader=_WindowsProcessReader(), _clock_ns=time.monotonic_ns,
        _backend_kind='WINDOWS_BORROWED_HANDLE_QUERY_IMPLEMENTED_NOT_QUALIFIED')
