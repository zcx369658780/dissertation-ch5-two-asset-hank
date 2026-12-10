"""Lazy Win32 lifecycle adapter; public execution still refuses.

Fixed declarations and prelaunch byte checks are not durable admission or
proof of executed-source identity. This slice exercises fake Win32 APIs only.
"""
import ctypes
from ctypes import wintypes as w
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time

from . import outer_worker_lifecycle as lifecycle
from . import temp31_toy_supervisor as native
from . import outer_worker_capsule as capsules

jobs = lifecycle.jobs
telemetry = lifecycle.telemetry
FIELDS = {'schema', 'worker_path', 'worker_sha256', 'python_executable', 'python_executable_sha256',
          'working_directory', 'argv', 'environment'}
CAPSULE_SCHEMA = 'CH5_CAPSULE_PYTHON_WORKER_DECLARATION_V1'
FIRST_RETURN_CAPSULE_SCHEMA='CH5_FIRST_RETURN_CAPSULE_PYTHON_WORKER_DECLARATION_V1'
CAPSULE_SCHEMAS=(CAPSULE_SCHEMA,FIRST_RETURN_CAPSULE_SCHEMA)


def _require(ok, code):
    if not ok: raise ValueError(code)


def _sha(raw): return hashlib.sha256(raw).hexdigest()


def _safe(value):
    path = Path(value)
    _require(path.is_absolute() and '..' not in path.parts, 'EXACT_ABSOLUTE_WORKER_PATH_REQUIRED')
    for p in (*reversed(path.parents), path):
        info = p.lstat()
        _require(not stat.S_ISLNK(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & 0x400,
                 'WORKER_REPARSE_PATH_DENIED')
    return path


def _read(path, limit):
    path = _safe(path); before = path.stat()
    _require(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= limit, 'BOUNDED_WORKER_FILE_REQUIRED')
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        _require((opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino), 'WORKER_FILE_CHANGED')
        raw = stream.read(limit+1)
    after = path.stat(); _safe(path)
    _require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
             (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) and len(raw) == before.st_size,
             'WORKER_FILE_CHANGED')
    return raw


def _parse(raw, allowed_root):
    _require(type(raw) is bytes and 0 < len(raw) <= 1024*1024, 'EXACT_BOUNDED_WORKER_DECLARATION_BYTES_REQUIRED')
    def pairs(items):
        result = {}
        for key, value in items:
            _require(key not in result, 'DUPLICATE_WORKER_DECLARATION_KEY'); result[key] = value
        return result
    d = json.loads(raw, object_pairs_hook=pairs)
    capsule_route = type(d) is dict and d.get('schema') in CAPSULE_SCHEMAS
    expected_fields = FIELDS | {'capsule_path', 'capsule_sha256', 'attempt_path', 'bootstrap_sha256'} if capsule_route else FIELDS
    _require(type(d) is dict and set(d) == expected_fields and d['schema'] in
             ('CH5_FIXED_PYTHON_WORKER_DECLARATION_V1', *CAPSULE_SCHEMAS),
             'EXACT_WORKER_DECLARATION_SCHEMA_REQUIRED')
    _require(all(type(d[k]) is str and '\0' not in d[k] for k in
                 ('worker_path', 'python_executable', 'working_directory')), 'EXACT_WORKER_PATH_STRINGS_REQUIRED')
    root = _safe(allowed_root); worker = _safe(d['worker_path']); cwd = _safe(d['working_directory'])
    _require(root.is_dir() and cwd.is_dir() and (worker == root or root in worker.parents)
             and (cwd == root or root in cwd.parents) and worker.suffix.lower() == '.py', 'WORKER_OUTSIDE_DECLARED_ROOT')
    _require(Path(d['python_executable']) == Path(sys.executable).absolute(), 'CURRENT_FIXED_PYTHON_EXECUTABLE_REQUIRED')
    for key in ('worker_sha256', 'python_executable_sha256'):
        _require(type(d[key]) is str and len(d[key]) == 64 and all(ch in '0123456789abcdef' for ch in d[key]),
                 'EXACT_WORKER_FILE_DIGEST_REQUIRED')
    _require(type(d['argv']) is list and len(d['argv']) <= 32
             and all(type(a) is str and len(a) <= 4096 and '\0' not in a for a in d['argv']), 'EXPLICIT_WORKER_ARGUMENTS_REQUIRED')
    env = d['environment']
    _require(type(env) is dict and env and all(type(k) is str and k and '=' not in k and '\0' not in k
             and type(v) is str and '\0' not in v for k, v in env.items()), 'EXPLICIT_CHILD_ENVIRONMENT_REQUIRED')
    _require(len({k.upper() for k in env}) == len(env) and env.get('SystemRoot') and env.get('PATH')
             and all(env.get(k) == '1' for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS')),
             'EXACT_UNIQUE_CHILD_ENVIRONMENT_AND_THREADS_REQUIRED')
    _require(_sha(_read(worker, 1024*1024)) == d['worker_sha256']
             and _sha(_read(d['python_executable'], 64*1024*1024)) == d['python_executable_sha256'], 'WORKER_OR_PYTHON_BYTES_CHANGED')
    command = subprocess.list2cmdline([d['python_executable'], '-I', '-S', '-B', '-X', 'utf8', d['worker_path'], *d['argv']])
    if capsule_route:
        _capsule(d, root)
        command = _capsule_command(d, '0'*64)
    environment = '\0'.join(k+'='+v for k, v in sorted(env.items(), key=lambda item:item[0].upper()))+'\0\0'
    _require(len(command.encode('utf-16-le'))//2 < 32767 and len(environment.encode('utf-16-le'))//2 < 32767,
             'BOUNDED_WINDOWS_LAUNCH_BLOCK_REQUIRED')
    return d, command, environment


def _capsule(d, root):
    _require(all(type(d[k]) is str and '\0' not in d[k] for k in ('capsule_path','capsule_sha256','attempt_path','bootstrap_sha256')),
             'EXPLICIT_CAPSULE_PATHS_AND_DIGEST_REQUIRED')
    _require(d['bootstrap_sha256'] == capsules.sha(_bootstrap_source(d).encode()), 'PINNED_BOOTSTRAP_SOURCE_CHANGED')
    path = _safe(d['capsule_path']); attempt = Path(d['attempt_path']); parent = _safe(attempt.parent)
    _require((root == path.parent or root in path.parents) and attempt.is_absolute() and '..' not in attempt.parts
             and (parent == root or root in parent.parents), 'CAPSULE_OUTSIDE_DECLARED_ROOT')
    capsule = capsules.decode_worker_capsule(_read(path, 2*1024*1024), d['capsule_sha256'])
    metadata = json.loads(capsule.metadata_json)
    _require(metadata['source_sha256'] == d['worker_sha256'] and metadata['argv'] == d['argv']
             and attempt.name == metadata['record_sha256']+'.attempt.json', 'CAPSULE_DECLARATION_OR_RECORD_CHANGED')
    return capsule


def _bootstrap_source(d):
    if d['schema']==FIRST_RETURN_CAPSULE_SCHEMA:
        from .outer_first_return_bootstrap import BOOTSTRAP_SOURCE
        return BOOTSTRAP_SOURCE
    return capsules.BOOTSTRAP_SOURCE


def _capsule_command(d, attempt_sha256, bootstrap_source=None,first_return_context=None):
    extra=[]
    if d['schema']==FIRST_RETURN_CAPSULE_SCHEMA:
        raw=b'{}' if first_return_context is None else first_return_context
        _require(type(raw) is bytes and 0<len(raw)<=16384,'BOUNDED_FIRST_RETURN_COMMAND_CONTEXT_REQUIRED')
        extra=[raw.decode('utf-8'),_sha(raw)]
    return subprocess.list2cmdline([d['python_executable'], '-I', '-S', '-B', '-X', 'utf8', '-c',
        _bootstrap_source(d) if bootstrap_source is None else bootstrap_source,
        d['capsule_path'], d['capsule_sha256'], d['attempt_path'], attempt_sha256,*extra])


@dataclass
class _NativeState:
    kernel: object = None
    owned: dict = field(default_factory=dict)
    limits_set: bool = False
    assigned: bool = False
    launch_attempted: bool = False
    resume_attempted: bool = False
    attempt_sha256: object = None
    bootstrap_source: object = None
    first_return_attempt: object = None


@dataclass(frozen=True, init=False)
class NativeWorkerBackend:
    plan: object
    declaration_json: bytes
    allowed_root: object
    _state: _NativeState = field(repr=False)
    native_lifecycle_backend_implemented: bool = field(default=True, init=False)

    def __init__(self, *_args, **_kwargs): raise ValueError('NATIVE_WORKER_BACKEND_FACTORY_REQUIRED')

    def _launch_guard(self):
        _require(self.plan.status == 'ATTEMPTED' and getattr(self.plan._attempt, '_native_backend_owner', None) is self,
                 'PRIVATE_CONSUMED_LIFECYCLE_PLAN_REQUIRED')
        lifecycle._check(self.plan)
        if self.plan.counter._first_return_profile is not None or self._state.first_return_attempt is not None:
            from .outer_first_return_attempt_contract import require_first_return_saved_inputs_consumed
            require_first_return_saved_inputs_consumed(self._state.first_return_attempt,
                self.plan.counter,self.plan.identity,self.declaration_json)
        _require(_sha(self.declaration_json) == self.plan.worker_declaration_sha256, 'WORKER_DECLARATION_PIN_CHANGED')
        d, command, env = _parse(self.declaration_json, self.allowed_root)
        if d['schema'] in CAPSULE_SCHEMAS:
            capsules.check_context(_capsule(d, self.allowed_root), self.plan.identity)
            _require(capsules.sha(self._state.bootstrap_source.encode()) == d['bootstrap_sha256'],
                     'PREPARED_BOOTSTRAP_SOURCE_CHANGED')
            context=None
            if d['schema']==FIRST_RETURN_CAPSULE_SCHEMA:
                from .outer_first_return_bootstrap import prepare_first_return_bootstrap_context
                context=prepare_first_return_bootstrap_context(self._state.first_return_attempt,
                    capsule_attempt_sha256=self._state.attempt_sha256 or '0'*64)
            command = _capsule_command(d, self._state.attempt_sha256 or '0'*64, self._state.bootstrap_source,context)
            _require(len(command.encode('utf-16-le'))//2<32767,'BOUNDED_WINDOWS_FIRST_RETURN_COMMAND_REQUIRED')
        return d, command, env

    def _kernel(self):
        if self._state.kernel is None:
            k = native._kernel()
            for name, args, result in (
                ('GetProcessId', [w.HANDLE], w.DWORD),
                ('GetProcessTimes', [w.HANDLE, *[ctypes.POINTER(w.FILETIME)]*4], w.BOOL),
                ('K32GetProcessMemoryInfo', [w.HANDLE, ctypes.POINTER(telemetry._ProcessMemoryCounters), w.DWORD], w.BOOL),
                ('IsProcessInJob', [w.HANDLE, w.HANDLE, ctypes.POINTER(w.BOOL)], w.BOOL)):
                fn = getattr(k, name); fn.argtypes = args; fn.restype = result
            self._state.kernel = k
        return self._state.kernel

    def _owned(self, role, handle):
        _require(lifecycle._handle(handle) and self._state.owned.get(role) == handle, 'OWNED_NATIVE_HANDLE_REQUIRED')

    def _ok(self, value):
        if not value: raise OSError(ctypes.get_last_error(), 'NATIVE_WORKER_API_FAILED')
        return True

    def now_ns(self): return time.monotonic_ns()

    def create_job(self, resources):
        d, _command, _env = self._launch_guard(); _require('job' not in self._state.owned, 'NATIVE_JOB_ALREADY_CREATED')
        if d['schema'] in CAPSULE_SCHEMAS:
            contract=self._state.first_return_attempt
            budget=None if contract is None else contract._state['output_budget']
            self._state.attempt_sha256 = capsules.reserve_capsule_attempt(Path(d['attempt_path']),
                declaration_sha256=self.plan.worker_declaration_sha256, capsule_sha256=d['capsule_sha256'],
                record_sha256=self.plan.identity.binding_sha256,
                counter_identity_sha256=_sha(lifecycle.counters._identity_bytes(self.plan.identity)),
                **({} if budget is None else dict(output_budget=budget)))
        handle = self._kernel().CreateJobObjectW(None, None)  # Fresh unnamed Job, no name collision/fallback.
        self._ok(handle); resources.job_handle = int(handle)
        self._state.owned['job'] = int(handle)

    def set_job_limits(self, job, flags, workers, memory):
        self._owned('job', job)
        _require(flags == jobs.JOB_FLAGS and workers == 1 and type(memory) is int
                 and memory == self.plan.counter._limits['process_commit_bytes']
                 and 0 < memory < 1 << (ctypes.sizeof(ctypes.c_size_t)*8), 'EXACT_NATIVE_JOB_LIMITS_REQUIRED')
        info = native._Extended(); info.BasicLimitInformation.LimitFlags = flags
        info.BasicLimitInformation.ActiveProcessLimit = workers; info.ProcessMemoryLimit = memory
        self._ok(self._kernel().SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)))
        self._state.limits_set = True; return True

    def _job_info(self, job):
        self._owned('job', job); k = self._kernel(); limits = native._Extended(); account = jobs._Accounting()
        self._ok(k.QueryInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits), None))
        self._ok(k.QueryInformationJobObject(job, 1, ctypes.byref(account), ctypes.sizeof(account), None))
        return limits, account

    def query_job_setup(self, job):
        limits, account = self._job_info(job)
        return lifecycle.JobSetupObservation(int(limits.BasicLimitInformation.LimitFlags),
            int(limits.BasicLimitInformation.ActiveProcessLimit), int(limits.ProcessMemoryLimit),
            int(account.TotalProcesses), int(account.ActiveProcesses))

    def create_suspended(self, resources, worker_sha256):
        d, command, env = self._launch_guard()
        _require(worker_sha256 == self.plan.worker_declaration_sha256 and self._state.limits_set
                 and not self._state.launch_attempted, 'ONE_FIXED_SUSPENDED_CREATION_REQUIRED')
        _require(d['schema'] not in CAPSULE_SCHEMAS or self._state.attempt_sha256 is not None,
                 'PERSISTENT_CAPSULE_ATTEMPT_RESERVATION_REQUIRED')
        self._state.launch_attempted = True; startup = native._Startup(); startup.cb = ctypes.sizeof(startup)
        if self._state.first_return_attempt is not None and self._state.first_return_attempt._state['output_allocation_raw'] is not None:
            startup.dwFlags=0x100  # STARTF_USESTDHANDLES: no inherited console/file streams.
            startup.hStdInput=startup.hStdOutput=startup.hStdError=None
        process = native._Process()
        ok = self._kernel().CreateProcessW(d['python_executable'], ctypes.create_unicode_buffer(command),
            None, None, False, 0x08000404, ctypes.create_unicode_buffer(env), d['working_directory'],
            ctypes.byref(startup), ctypes.byref(process))
        # Failure leaves PROCESS_INFORMATION undefined: never adopt those values.
        self._ok(ok)
        for role, attr, output in (('process', 'process_handle', process.hProcess), ('thread', 'thread_handle', process.hThread)):
            if output: setattr(resources, attr, int(output)); self._state.owned[role] = int(output)
        if process.dwProcessId: resources.process_id = int(process.dwProcessId)
        resources.created_suspended = True
        observation = self.read_process(resources.process_handle)
        _require(observation.process_id == resources.process_id, 'CREATED_PROCESS_PID_CHANGED')
        resources.creation_time_100ns = observation.creation_time_100ns

    def assign_process(self, job, process):
        self._owned('job', job); self._owned('process', process)
        self._ok(self._kernel().AssignProcessToJobObject(job, process)); self._state.assigned = True; return True

    def read_process(self, process):
        self._owned('process', process); reader = telemetry._WindowsProcessReader(); reader._kernel = self._kernel()
        return reader(process)

    def read_job(self, job, process):
        self._owned('job', job); self._owned('process', process)
        reader = jobs._WindowsJobReader(); reader._kernel = self._kernel(); return reader(job, process)

    def resume_thread(self, thread):
        self._owned('thread', thread)
        _require(self._state.assigned and not self._state.resume_attempted, 'ONE_ASSIGNED_RESUME_REQUIRED')
        self._state.resume_attempted = True; return int(self._kernel().ResumeThread(thread))

    def wait_process(self, process, timeout_ms):
        self._owned('process', process)
        _require(type(timeout_ms) is int and 0 <= timeout_ms < 0xFFFFFFFF, 'FINITE_NATIVE_WAIT_REQUIRED')
        value = int(self._kernel().WaitForSingleObject(process, timeout_ms))
        if value == 0: return 'EXITED'
        if value == 0x102: return 'TIMEOUT'
        raise OSError(ctypes.get_last_error(), 'UNKNOWN_NATIVE_WAIT_STATE')

    def exit_code(self, process):
        self._owned('process', process); value = w.DWORD()
        self._ok(self._kernel().GetExitCodeProcess(process, ctypes.byref(value))); return int(value.value)

    def terminate_job(self, job, code):
        self._owned('job', job); return self._ok(self._kernel().TerminateJobObject(job, code))

    def terminate_process(self, process, code):
        self._owned('process', process); return self._ok(self._kernel().TerminateProcess(process, code))

    def job_active_processes(self, job):
        _limits, account = self._job_info(job); return int(account.ActiveProcesses)

    def close_handle(self, handle):
        roles = [role for role, value in self._state.owned.items() if value == handle]
        _require(lifecycle._handle(handle) and len(roles) == 1, 'OWNED_NATIVE_CLOSE_REQUIRED')
        self._ok(self._kernel().CloseHandle(handle)); del self._state.owned[roles[0]]; return True

    def snapshot(self):
        return lifecycle.counters._canonical(dict(scope='NATIVE_WORKER_BACKEND_OFFLINE_PREPARATION',
            declaration_sha256=_sha(self.declaration_json), owned_roles=sorted(self._state.owned),
            launch_attempted=self._state.launch_attempted, native_lifecycle_backend_implemented=True,
            capsule_attempt_sha256=self._state.attempt_sha256, attempt_reservation_is_run_authority=False,
            actual_OS_backend_qualified=False, worker_source_runtime_binding_verified=False,
            actual_worker_lifecycle_qualified=False, scientific_acceptance=False, consumer_ready=False,
            runtime_admitted=False, OS_limit_enforcement=False, hard_wall_deadline_enforced=False))


def prepare_native_worker_backend(plan, declaration_json, *, allowed_root,first_return_attempt=None):
    _require(type(plan) is lifecycle.PreparedWorkerLifecycle and plan.status == 'PREPARED', 'UNUSED_LIFECYCLE_PLAN_REQUIRED')
    lifecycle._check(plan)
    _require(type(declaration_json) is bytes and _sha(declaration_json) == plan.worker_declaration_sha256,
             'EXACT_FIXED_WORKER_DECLARATION_PIN_REQUIRED')
    _require(getattr(plan._attempt, '_native_backend_owner', None) is None, 'NATIVE_BACKEND_ALREADY_PREPARED')
    if plan.counter._first_return_profile is not None or first_return_attempt is not None:
        from .outer_first_return_attempt_contract import FirstReturnAttemptContract
        _require(type(first_return_attempt) is FirstReturnAttemptContract
            and first_return_attempt.counter is plan.counter and first_return_attempt.identity is plan.identity,
            'FIRST_RETURN_ATTEMPT_CONTRACT_REQUIRED_FOR_PARTIAL_PROFILE')
        first_return_attempt.check()
        _require(json.loads(first_return_attempt.contract_json)['cleanup_wait_ms']==plan.cleanup_wait_ms,
            'FIRST_RETURN_NATIVE_CLEANUP_WAIT_CHANGED')
    d, _command, _env = _parse(declaration_json, allowed_root)
    if d['schema'] in CAPSULE_SCHEMAS:capsules.check_context(_capsule(d, Path(allowed_root)), plan.identity)
    if d['schema']==FIRST_RETURN_CAPSULE_SCHEMA:
        _require(first_return_attempt is not None and first_return_attempt._state['output_allocation_raw'] is not None
            and json.loads(first_return_attempt._state['output_allocation_raw'])['schema']=='CH5_FIRST_RETURN_FIXED_OUTPUT_ALLOCATION_V2',
            'PREPAID_FIRST_RETURN_NATIVE_CONTRACT_REQUIRED')
    backend = object.__new__(NativeWorkerBackend)
    for k, v in dict(plan=plan, declaration_json=declaration_json, allowed_root=Path(allowed_root),
                     _state=_NativeState(first_return_attempt=first_return_attempt)).items(): object.__setattr__(backend, k, v)
    if d['schema'] in CAPSULE_SCHEMAS:backend._state.bootstrap_source = _bootstrap_source(d)
    plan._attempt._native_backend_owner = backend
    return backend


def execute_native_worker_backend(backend):
    _require(type(backend) is NativeWorkerBackend, 'EXACT_NATIVE_WORKER_BACKEND_REQUIRED')
    raise ValueError('NATIVE_WORKER_BACKEND_RUNTIME_NOT_ADMITTED')
