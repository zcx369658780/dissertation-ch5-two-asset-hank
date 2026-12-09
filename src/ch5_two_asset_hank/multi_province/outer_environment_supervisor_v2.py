"""Independent environment-only V2. No execution decision is installed.

Only the new fixed worker can launch. Native Job support and installation
metadata inspection are reused byte-for-byte; old scientific launch APIs and
authority/ledger paths are never invoked. Each fixed case is single-use.
"""
import ctypes
from ctypes import wintypes as w
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import stat
import subprocess
import sys
import time

ROOT = Path(__file__).absolute().parents[3]
CONTRACT = ROOT/'validators/multi_province/outer_environment_v2_20261106/contract.json'
WORKER = ROOT/'validators/multi_province/outer_environment_worker_v2_20261106.py'
NATIVE = ROOT/'src/ch5_two_asset_hank/multi_province/temp31_toy_supervisor.py'
ENVIRONMENT = ROOT/'src/ch5_two_asset_hank/multi_province/temp31_worker_supervisor.py'
OUTPUT = ROOT.parent/'LOCAL_ONLY_CH5_B3_ENVIRONMENT_V2_20261106'
SCOPE = 'B3_ENVIRONMENT_ONLY_V2_NO_MODEL'
DECISION = ROOT/'validators/multi_province/outer_environment_v2_20261106/execution_decision.json'
CASES = {
    'environment_case': dict(wall_seconds=30, memory_bytes=2*1024**3, job_process_limit=2),
}
THREAD_ENVIRONMENT = {key: '1' for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS')}
IMPORT_ENVIRONMENT = {'OPENBLAS_MAIN_FREE': '1'}


def require(ok, code):
    if not ok:
        raise ValueError(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def safe(path):
    path = Path(path)
    require(path.is_absolute() and '..' not in path.parts, 'EXACT_ABSOLUTE_PATH_REQUIRED')
    for p in (*reversed(path.parents), path):
        try: info = os.lstat(p)
        except FileNotFoundError: continue
        require(not stat.S_ISLNK(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & 0x400,
                'REPARSE_OR_SYMLINK_STOP')
    return path


def read(path):
    path = safe(path); before = path.stat()
    require(stat.S_ISREG(before.st_mode) and before.st_size <= 4*1024*1024, 'BOUNDED_REGULAR_FILE_REQUIRED')
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino), 'OPEN_FILE_CHANGED')
        raw = stream.read(4*1024*1024+1)
    after = path.stat(); safe(path)
    require((before.st_size, before.st_mtime_ns, before.st_ino) ==
            (after.st_size, after.st_mtime_ns, after.st_ino) and len(raw) == before.st_size, 'FILE_CHANGED')
    return raw


def write_new(path, value):
    path = safe(path)
    with path.open('xb') as stream:
        stream.write(canonical(value)+b'\n'); stream.flush(); os.fsync(stream.fileno())


def load_fixed(path, digest, name):
    raw = read(path); require(sha(raw) == digest, 'FIXED_SUPPORT_PIN_MISMATCH')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); sys.modules[name] = module
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module


def validate_contract(plan):
    require(type(plan) is dict and plan.get('scope') == SCOPE and plan.get('cases') == CASES,
            'FIXED_NO_MODEL_CASES_REQUIRED')
    require(plan.get('scientific_function_limit') == 0 and type(plan.get('scientific_function_limit')) is int
            and plan.get('scientific_run_authorized') is False and plan.get('automatic_retries') == 0
            and type(plan.get('automatic_retries')) is int and plan.get('worker_attempts_per_case') == 1
            and type(plan.get('worker_attempts_per_case')) is int
            and plan.get('readonly_ver_attempt_limit') == 1 and type(plan.get('readonly_ver_attempt_limit')) is int,
            'NO_SCIENCE_OR_RETRY_AUTHORITY')
    for limits in plan['cases'].values():
        require(all(type(limits[key]) is int for key in ('wall_seconds', 'memory_bytes', 'job_process_limit')),
                'INTEGER_RESOURCE_LIMITS_REQUIRED')
    require(plan.get('source_root') == str(ROOT) and plan.get('output_root') == str(OUTPUT), 'FIXED_ROOT_BINDING_REQUIRED')
    expected = {str(WORKER.relative_to(ROOT)).replace('\\', '/'),
        str(Path(__file__).absolute().relative_to(ROOT)).replace('\\', '/'),
        str(NATIVE.relative_to(ROOT)).replace('\\', '/'), str(ENVIRONMENT.relative_to(ROOT)).replace('\\', '/'),
        'validators/multi_province/outer_ha_blackbox_20261106/source_manifest.json'}
    require(set(plan['code_pins']) == expected, 'EXACT_INFRASTRUCTURE_PIN_SET_REQUIRED')
    require(plan.get('child_thread_environment') == THREAD_ENVIRONMENT, 'FIXED_CHILD_THREADS_REQUIRED')
    require(plan.get('child_import_environment') == IMPORT_ENVIRONMENT, 'FIXED_CHILD_IMPORT_ENV_REQUIRED')
    require(plan.get('execution_decision_required') is True, 'EXPLICIT_NO_MODEL_DECISION_REQUIRED')
    for rel, pin in plan['code_pins'].items():
        require(not Path(rel).is_absolute() and '..' not in Path(rel).parts and ':' not in rel,
                'PIN_PATH_ESCAPE')
        require(type(pin) is dict and type(pin.get('byte_count')) is int and pin['byte_count'] > 0
                and type(pin.get('sha256')) is str and len(pin['sha256']) == 64
                and all(c in '0123456789abcdef' for c in pin['sha256']), 'INVALID_CODE_PIN')


def child_environment():
    env = dict(os.environ)
    # Build a new child block; never call putenv or mutate the parent mapping.
    for key in tuple(env):
        if key.upper() in IMPORT_ENVIRONMENT: del env[key]
    env.update(THREAD_ENVIRONMENT); env.update(IMPORT_ENVIRONMENT)
    return ctypes.create_unicode_buffer('\0'.join(key+'='+value for key, value in
        sorted(env.items(), key=lambda item: item[0].upper()))+'\0\0')


def verify_child(proof, result, pre, case, manifest_sha):
    require(proof['pid'] == pre['pid'] and proof['parent_pid'] == os.getpid()
            and proof['manifest_sha256'] == manifest_sha and proof['case'] == case
            and proof['job_name'] == pre['job_name'] and proof['job_member'] is True
            and proof['flags'] == 0x2108 and proof['limits'] == CASES[case]
            and proof['thread_environment'] == THREAD_ENVIRONMENT
            and proof['import_environment'] == IMPORT_ENVIRONMENT, 'CHILD_JOB_PROOF_MISMATCH')
    if result is not None:
        require(result['pid'] == pre['pid'] and result['manifest_sha256'] == manifest_sha
                and result['case'] == case and type(result['scientific_function_bodies']) is int
                and result['scientific_function_bodies'] == 0 and result['scientific_entry_attempts'] == 0
                and result['scientific_run_authorized'] is False, 'WORKER_RESULT_BINDING_CHANGED')
        require(result.get('status') in ('NO_MODEL_RETURN', 'WORKER_STOP_NO_RETRY'),
                'UNKNOWN_WORKER_STATUS')
        if case == 'environment_case' and result['status'] == 'NO_MODEL_RETURN':
            require(type(result.get('definitions_loaded')) is int and result['definitions_loaded'] == 24
                    and result.get('actual_numpy_scipy_imports') is True
                    and type(result.get('readonly_ver_attempts')) is int and 0 <= result['readonly_ver_attempts'] <= 1
                    and result.get('public_package_initializers_executed') is False,
                    'ENVIRONMENT_RESULT_INCOMPLETE')


def verified_stop_error(stop, result):
    require(type(stop) is dict and type(stop.get('error')) is str and 0 < len(stop['error']) <= 2048
            and type(stop.get('scientific_entry_attempts')) is int
            and stop['scientific_entry_attempts'] == result['scientific_entry_attempts'] == 0
            and type(stop.get('readonly_ver_attempts')) is int and 0 <= stop['readonly_ver_attempts'] <= 1,
            'WORKER_STOP_DIAGNOSTIC_INVALID')
    return stop['error']


def require_execution_decision(plan, contract_sha):
    # This separate record is deliberately absent in preparation. No caller bool.
    safe(DECISION)
    require(DECISION.is_file(), 'NO_MODEL_ENVIRONMENT_DECISION_NOT_ISSUED')
    raw = read(DECISION); actual = json.loads(raw)
    expected = dict(schema='ch5.no_model.environment_execution_decision.v2',
        scope=SCOPE, status='ISSUED_EXPLICIT_NO_MODEL_ENVIRONMENT_ONLY',
        contract_sha256=contract_sha, output_root=str(OUTPUT), case='environment_case',
        case_limits=CASES['environment_case'], worker_attempts=1, automatic_retries=0,
        readonly_ver_attempt_limit=1, scientific_function_limit=0,
        scientific_run_authorized=False, scientific_acceptance=False, model_activation=False)
    require(canonical(actual) == canonical(expected), 'NO_MODEL_EXECUTION_DECISION_MISMATCH')
    return sha(raw)


def read_contract(expected_sha):
    raw = read(CONTRACT); require(sha(raw) == expected_sha, 'NO_MODEL_CONTRACT_SHA_MISMATCH')
    plan = json.loads(raw); validate_contract(plan)
    for rel, pin in plan['code_pins'].items():
        value = read(ROOT/rel)
        require(len(value) == pin['byte_count'] and sha(value) == pin['sha256'], 'INFRASTRUCTURE_SOURCE_CHANGED')
    source = json.loads(read(ROOT/'validators/multi_province/outer_ha_blackbox_20261106/source_manifest.json'))
    require(source['kind'] == 'STATIC_RELATIVE_IMPORT_CLOSURE_NOT_RUNTIME_ADMISSION'
            and len(source['files']) == 24 and not source['unresolved_relative_imports'], 'FIXED_DEFINITION_SOURCE_SET_REQUIRED')
    for pin in source['files']:
        value = read(ROOT/pin['path'])
        require(len(value) == pin['byte_count'] and sha(value) == pin['sha256'], 'DEFINITION_SOURCE_CHANGED')
    return plan, source


class _Accounting(ctypes.Structure):
    _fields_ = [('TotalUserTime', ctypes.c_longlong), ('TotalKernelTime', ctypes.c_longlong),
        ('ThisPeriodTotalUserTime', ctypes.c_longlong), ('ThisPeriodTotalKernelTime', ctypes.c_longlong),
        ('TotalPageFaultCount', w.DWORD), ('TotalProcesses', w.DWORD),
        ('ActiveProcesses', w.DWORD), ('TotalTerminatedProcesses', w.DWORD)]


def launch_case(case, contract_sha):
    require(type(case) is str and case in CASES, 'NO_MODEL_FIXED_CASE_ONLY')
    plan, _source = read_contract(contract_sha)
    decision_sha = require_execution_decision(plan, contract_sha)
    require(os.name == 'nt', 'WINDOWS_JOB_REQUIRED')
    require(sha(Path(sys.executable).read_bytes()) == plan['python_executable_sha256'], 'PYTHON_EXECUTABLE_CHANGED')
    root = safe(OUTPUT); root.mkdir(exist_ok=True)
    target = safe(root/case); target.mkdir(exist_ok=False)
    manifest = dict(scope=SCOPE, case=case, contract_sha256=contract_sha,
        execution_decision_sha256=decision_sha, parent_pid=os.getpid(),
        case_limits=plan['cases'][case], attempts_consumed=1, automatic_retries=0,
        scientific_run_authorized=False, scientific_acceptance=False, model_activation=False)
    write_new(target/'CLAIM.json', manifest); manifest_sha = sha(read(target/'CLAIM.json'))
    native_pin = plan['code_pins'][str(NATIVE.relative_to(ROOT)).replace('\\', '/')]['sha256']
    native = None; process = None; limits = plan['cases'][case]
    k = job = None; assigned = resumed = False; cleanup = True; exit_code = None; peak = 0; active = None
    outcome = 'SETUP_STOP_NO_RETRY'; error = None; started = time.monotonic()
    try:
        metadata = load_fixed(ENVIRONMENT, plan['code_pins'][str(ENVIRONMENT.relative_to(ROOT)).replace('\\', '/')]['sha256'],
                              '_b3_environment_metadata_only')
        require(metadata.inspect_environment_metadata() == plan['environment'], 'ENVIRONMENT_BEFORE_LAUNCH_CHANGED')
        native = load_fixed(NATIVE, native_pin, '_b3_environment_v2_native_support')
        process = native._Process()
        k = native._kernel(); job_name = 'Local\\CH5_B3_NO_MODEL_'+os.urandom(16).hex()
        job = k.CreateJobObjectW(None, job_name); native._ok(job)
        require(ctypes.get_last_error() != 183, 'JOB_NAME_COLLISION_STOP')
        info = native._Extended(); flags = 0x2108
        info.BasicLimitInformation.LimitFlags = flags
        info.BasicLimitInformation.ActiveProcessLimit = limits['job_process_limit']
        info.ProcessMemoryLimit = limits['memory_bytes']
        native._ok(k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)))
        actual = native._Extended(); native._ok(k.QueryInformationJobObject(job, 9, ctypes.byref(actual), ctypes.sizeof(actual), None))
        require(actual.BasicLimitInformation.LimitFlags == flags
                and actual.BasicLimitInformation.ActiveProcessLimit == limits['job_process_limit']
                and actual.ProcessMemoryLimit == limits['memory_bytes'], 'ACTUAL_JOB_LIMIT_READBACK_FAILED')
        command = subprocess.list2cmdline([sys.executable, '-I', '-S', '-B', '-X', 'utf8', str(WORKER), str(target), manifest_sha])
        startup = native._Startup(); startup.cb = ctypes.sizeof(startup)
        env = child_environment()
        native._ok(k.CreateProcessW(sys.executable, ctypes.create_unicode_buffer(command), None, None, False,
            0x4 | 0x08000000 | 0x400, env, str(target), ctypes.byref(startup), ctypes.byref(process)))
        native._ok(k.AssignProcessToJobObject(job, process.hProcess)); assigned = True
        pre = dict(pid=process.dwProcessId, parent_pid=os.getpid(),
            manifest_sha256=manifest_sha, created_suspended=True, assigned_before_resume=True,
            job_name=job_name, flags=flags, **limits)
        write_new(target/'PRE_RESUME_JOB.json', pre)
        require(time.monotonic()-started < limits['wall_seconds'], 'PRE_RESUME_DEADLINE')
        previous = k.ResumeThread(process.hThread); resumed = previous != 0xFFFFFFFF
        require(previous == 1, 'RESUME_STATE_UNKNOWN')
        wait = k.WaitForSingleObject(process.hProcess, max(1, math.ceil((limits['wall_seconds']-time.monotonic()+started)*1000)))
        if wait == 0x102:
            native._ok(k.TerminateJobObject(job, 124)); require(k.WaitForSingleObject(process.hProcess, 5000) == 0, 'TIMEOUT_TERMINATION_UNCONFIRMED')
            outcome = 'TIMEOUT_TERMINATED_NO_RETRY'
        else:
            require(wait == 0, 'WAIT_STATE_UNKNOWN'); outcome = 'EXIT_WITHOUT_VERIFIED_RETURN'
        code = w.DWORD(); native._ok(k.GetExitCodeProcess(process.hProcess, ctypes.byref(code))); exit_code = int(code.value)
        stats = native._Extended(); native._ok(k.QueryInformationJobObject(job, 9, ctypes.byref(stats), ctypes.sizeof(stats), None))
        peak = int(stats.PeakProcessMemoryUsed)
        proof = json.loads(read(target/'CHILD_JOB_PROOF.json'))
        verify_child(proof, None, pre, case, manifest_sha)
        if (target/'WORKER_RESULT.json').is_file():
            result = json.loads(read(target/'WORKER_RESULT.json'))
            verify_child(proof, result, pre, case, manifest_sha)
            if exit_code == 0 and result['status'] == 'NO_MODEL_RETURN': outcome = 'NO_MODEL_RETURN_VERIFIED'
            else:
                outcome = 'WORKER_STOP_NO_RETRY'
                require(exit_code == 70 and result['status'] == 'WORKER_STOP_NO_RETRY',
                        'WORKER_STATUS_EXIT_MISMATCH')
                error = verified_stop_error(json.loads(read(target/'WORKER_STOP.json')), result)
        account = _Accounting(); native._ok(k.QueryInformationJobObject(job, 1, ctypes.byref(account), ctypes.sizeof(account), None))
        active = int(account.ActiveProcesses); require(active == 0, 'JOB_NOT_EMPTY_AFTER_WORKER_EXIT')
    except BaseException as exc:
        error = type(exc).__name__+':'+str(exc)
        outcome = 'EXECUTION_STOP_NO_RETRY' if resumed else 'SETUP_STOP_NO_RETRY'
    finally:
        if k and process is not None and process.hProcess and k.WaitForSingleObject(process.hProcess, 0) != 0:
            stopped = k.TerminateJobObject(job, 125) if assigned else k.TerminateProcess(process.hProcess, 125)
            cleanup = bool(stopped) and k.WaitForSingleObject(process.hProcess, 5000) == 0
        if k and job:
            account = _Accounting()
            empty = bool(k.QueryInformationJobObject(job, 1, ctypes.byref(account), ctypes.sizeof(account), None))
            active = int(account.ActiveProcesses) if empty else None
            if not empty or active != 0:
                cleanup = bool(k.TerminateJobObject(job, 125)) and cleanup
                account = _Accounting()
                empty = bool(k.QueryInformationJobObject(job, 1, ctypes.byref(account), ctypes.sizeof(account), None))
                active = int(account.ActiveProcesses) if empty else None
                cleanup = empty and active == 0 and cleanup
        if k:
            for handle in (process.hThread, process.hProcess, job):
                if handle: cleanup = bool(k.CloseHandle(handle)) and cleanup
    if not cleanup: outcome = 'CLEANUP_UNCONFIRMED_STOP'
    result = dict(scope=SCOPE, case=case, outcome=outcome, error=error, pid=getattr(process, 'dwProcessId', 0) or None,
        processes_started=int(bool(getattr(process, 'dwProcessId', 0))), exit_code=exit_code, job_assigned_before_resume=assigned and resumed,
        elapsed_seconds=time.monotonic()-started, peak_process_commit_bytes=peak, cleanup_verified=cleanup,
        final_job_active_processes=active, attempts_consumed=1, automatic_retries=0,
        execution_decision_sha256=decision_sha, scientific_run_authorized=False,
        scientific_acceptance=False, consumer_ready=False, model_activation=False, limits=limits)
    write_new(target/'FINAL_NO_MODEL_RECEIPT.json', result)
    return result
