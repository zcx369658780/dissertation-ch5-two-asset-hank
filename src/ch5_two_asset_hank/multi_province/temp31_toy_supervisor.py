"""Windows single-process toy supervisor, never a scientific runner.

No arbitrary script, command or callback is accepted. Win32 job limits are set
and queried before the suspended fixed toy is resumed. No breakaway/fallback.
"""
from dataclasses import asdict, dataclass, field
import ctypes
from ctypes import wintypes as w
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

class ToyProbeBlocked(ValueError):pass

def _require(ok,code):
    if not ok:raise ToyProbeBlocked(code)

def _safe(path):
    _require(path.is_absolute() and '..' not in path.parts,'ABSOLUTE_EXACT_PATH_REQUIRED')
    for p in [path,*path.parents]:
        try:s=p.lstat()
        except FileNotFoundError:continue
        _require(not stat.S_ISLNK(s.st_mode) and not getattr(s,'st_file_attributes',0)&0x400,'REPARSE_OR_SYMLINK_STOP')

def _read(path):
    _safe(path);before=path.stat();_require(stat.S_ISREG(before.st_mode) and before.st_size<=1024*1024,'FILE_BOUNDARY')
    raw=path.read_bytes();after=path.stat()
    _require((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)==
             (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns),'FILE_CHANGED')
    return raw

def _write(path,value):
    _safe(path)
    with path.open('x',encoding='utf-8') as f:
        json.dump(value,f,sort_keys=True);f.flush();os.fsync(f.fileno())

@dataclass(frozen=True)
class ToyCodePins:
    worker_sha256:str
    preflight_sha256:str
    def __post_init__(self):
        _require(all(type(x) is str and re.fullmatch('[0-9a-f]{64}',x)
                 for x in (self.worker_sha256,self.preflight_sha256)),'INVALID_TOY_PIN')

@dataclass(frozen=True)
class ToyProbeReport:
    intent_id:str
    mode:str
    outcome:str
    pid:int|None
    exit_code:int|None
    processes_started:int
    elapsed_seconds:float
    job_assigned_before_resume:bool
    process_memory_limit_bytes:int
    peak_process_memory_bytes:int
    cleanup_verified:bool
    error_code:str|None
    scope:str=field(default='NON_SCIENTIFIC_TOY_ONLY',init=False)
    scientific_run_authorized:bool=field(default=False,init=False)
    runtime_ready_for_ha:bool=field(default=False,init=False)
    consumer_ready:bool=field(default=False,init=False)
    scientific_acceptance:bool=field(default=False,init=False)

SIZE=ctypes.c_size_t
class _Basic(ctypes.Structure):
    _fields_=[('PerProcessUserTimeLimit',ctypes.c_longlong),('PerJobUserTimeLimit',ctypes.c_longlong),
        ('LimitFlags',w.DWORD),('MinimumWorkingSetSize',SIZE),('MaximumWorkingSetSize',SIZE),
        ('ActiveProcessLimit',w.DWORD),('Affinity',SIZE),('PriorityClass',w.DWORD),('SchedulingClass',w.DWORD)]
class _IO(ctypes.Structure):
    _fields_=[(n,ctypes.c_ulonglong) for n in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]
class _Extended(ctypes.Structure):
    _fields_=[('BasicLimitInformation',_Basic),('IoInfo',_IO),('ProcessMemoryLimit',SIZE),
        ('JobMemoryLimit',SIZE),('PeakProcessMemoryUsed',SIZE),('PeakJobMemoryUsed',SIZE)]
class _Startup(ctypes.Structure):
    _fields_=[('cb',w.DWORD),('lpReserved',w.LPWSTR),('lpDesktop',w.LPWSTR),('lpTitle',w.LPWSTR),
        ('dwX',w.DWORD),('dwY',w.DWORD),('dwXSize',w.DWORD),('dwYSize',w.DWORD),
        ('dwXCountChars',w.DWORD),('dwYCountChars',w.DWORD),('dwFillAttribute',w.DWORD),
        ('dwFlags',w.DWORD),('wShowWindow',w.WORD),('cbReserved2',w.WORD),
        ('lpReserved2',ctypes.POINTER(ctypes.c_ubyte)),('hStdInput',w.HANDLE),('hStdOutput',w.HANDLE),('hStdError',w.HANDLE)]
class _Process(ctypes.Structure):
    _fields_=[('hProcess',w.HANDLE),('hThread',w.HANDLE),('dwProcessId',w.DWORD),('dwThreadId',w.DWORD)]

def _kernel():
    _require(os.name=='nt','WINDOWS_JOB_API_UNAVAILABLE')
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    signatures={
      'CreateJobObjectW':([ctypes.c_void_p,w.LPCWSTR],w.HANDLE),
      'SetInformationJobObject':([w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD],w.BOOL),
      'QueryInformationJobObject':([w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD,ctypes.c_void_p],w.BOOL),
      'AssignProcessToJobObject':([w.HANDLE,w.HANDLE],w.BOOL),
      'CreateProcessW':([w.LPCWSTR,w.LPWSTR,ctypes.c_void_p,ctypes.c_void_p,w.BOOL,w.DWORD,ctypes.c_void_p,w.LPCWSTR,ctypes.POINTER(_Startup),ctypes.POINTER(_Process)],w.BOOL),
      'ResumeThread':([w.HANDLE],w.DWORD),
      'WaitForSingleObject':([w.HANDLE,w.DWORD],w.DWORD),
      'GetExitCodeProcess':([w.HANDLE,ctypes.POINTER(w.DWORD)],w.BOOL),
      'TerminateJobObject':([w.HANDLE,w.UINT],w.BOOL),
      'TerminateProcess':([w.HANDLE,w.UINT],w.BOOL),
      'CloseHandle':([w.HANDLE],w.BOOL)}
    for name,(args,result) in signatures.items():
        f=getattr(k,name);f.argtypes=args;f.restype=result
    return k

def _ok(value):
    if not value:raise ctypes.WinError(ctypes.get_last_error())

MODES=frozenset({'success','crash','timeout','memory','counter_overflow','import_denied','descendant_denied','setup_stop'})

def run_toy_probe(evidence_root:str,intent_id:str,mode:str,pins:ToyCodePins,*,wall_seconds=3.0,memory_bytes=96*1024*1024)->ToyProbeReport:
    """One durable intent, one fixed toy process. Failed intents cannot be reused.

    Expectations must be pinned independently before invocation. Only toy-sized
    limits are supported; this cannot dispatch the proposed 120-second HA run.
    """
    _require(type(pins) is ToyCodePins and type(mode) is str and mode in MODES,'TOY_MODE_ONLY')
    _require(type(intent_id) is str and re.fullmatch('[A-Za-z0-9_-]{1,100}',intent_id),'INVALID_INTENT')
    _require(type(wall_seconds) in (int,float) and math.isfinite(wall_seconds) and .1<=wall_seconds<=5,'TOY_WALL_LIMIT')
    _require(type(memory_bytes) is int and 64*1024*1024<=memory_bytes<=256*1024*1024,'TOY_MEMORY_LIMIT')
    root=Path(evidence_root);_safe(root);_require(root.is_dir(),'EVIDENCE_ROOT_REQUIRED')
    repo=Path(__file__).absolute().parents[3]
    _require(root!=repo and repo not in root.parents,'EVIDENCE_OUTSIDE_SOURCE_REQUIRED')
    target=root/intent_id;_safe(target);_require(not target.exists(),'INTENT_ALREADY_EXISTS')
    try:target.mkdir(exist_ok=False)
    except FileExistsError as exc:raise ToyProbeBlocked('INTENT_ALREADY_EXISTS') from exc
    _write(target/'CLAIM.json',{'intent':intent_id,'mode':mode,'process_limit':1,'pins':asdict(pins),
        'wall_seconds':wall_seconds,'memory_bytes':memory_bytes,'scope':'NON_SCIENTIFIC_TOY_ONLY'})
    pi=_Process();k=None;job=None;resumed=False;assigned=False;peak=0;exit_code=None;error=None
    outcome='SETUP_STOPPED';cleanup=True;start=time.monotonic()
    try:
        worker=_read(repo/'tests/fixtures/temp31_toy_worker.py')
        preflight=_read(repo/'src/ch5_two_asset_hank/multi_province/temp31_execution_preflight.py')
        _require(hashlib.sha256(worker).hexdigest()==pins.worker_sha256
                 and hashlib.sha256(preflight).hexdigest()==pins.preflight_sha256,'TOY_CODE_PIN_MISMATCH')
        for name,raw in [('worker.py',worker),('preflight.py',preflight)]:
            with (target/name).open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        if mode=='setup_stop':raise ToyProbeBlocked('FIXTURE_SETUP_STOP')
        k=_kernel();job=k.CreateJobObjectW(None,None);_ok(job)
        info=_Extended();flags=0x8|0x100|0x2000
        info.BasicLimitInformation.LimitFlags=flags;info.BasicLimitInformation.ActiveProcessLimit=1
        info.ProcessMemoryLimit=memory_bytes
        _ok(k.SetInformationJobObject(job,9,ctypes.byref(info),ctypes.sizeof(info)))
        queried=_Extended();_ok(k.QueryInformationJobObject(job,9,ctypes.byref(queried),ctypes.sizeof(queried),None))
        _require(queried.BasicLimitInformation.LimitFlags==flags and queried.BasicLimitInformation.ActiveProcessLimit==1
                 and queried.ProcessMemoryLimit==memory_bytes,'JOB_LIMIT_READBACK_MISMATCH')
        command=subprocess.list2cmdline([sys.executable,'-I','-S','-B','-X','utf8',str(target/'worker.py'),mode,pins.worker_sha256,pins.preflight_sha256])
        si=_Startup();si.cb=ctypes.sizeof(si)
        _ok(k.CreateProcessW(sys.executable,ctypes.create_unicode_buffer(command),None,None,False,
              0x4|0x08000000,None,str(target),ctypes.byref(si),ctypes.byref(pi)))
        _ok(k.AssignProcessToJobObject(job,pi.hProcess));assigned=True
        _write(target/'PRE_RESUME_JOB_LIMITS.json',{'pid':pi.dwProcessId,'created_suspended':True,
            'job_assigned':True,'queried_limit_flags':queried.BasicLimitInformation.LimitFlags,
            'active_process_limit':queried.BasicLimitInformation.ActiveProcessLimit,
            'process_memory_limit_bytes':queried.ProcessMemoryLimit,'resume_called':False})
        _require(time.monotonic()-start<wall_seconds,'WALL_LIMIT_BEFORE_RESUME')
        previous=k.ResumeThread(pi.hThread)
        resumed=previous!=0xFFFFFFFF
        _require(previous==1,'RESUME_STATE_UNKNOWN')
        remaining=max(1,math.ceil((wall_seconds-(time.monotonic()-start))*1000))
        wait=k.WaitForSingleObject(pi.hProcess,remaining)
        if wait==0x102:
            outcome='TOY_TIMEOUT_STOP';_ok(k.TerminateJobObject(job,124))
            _require(k.WaitForSingleObject(pi.hProcess,5000)==0,'TERMINATION_UNCONFIRMED')
        else:_require(wait==0,'WAIT_STATE_UNKNOWN');outcome='TOY_EXIT_WITHOUT_RETURN'
        ec=w.DWORD();_ok(k.GetExitCodeProcess(pi.hProcess,ctypes.byref(ec)));exit_code=ec.value
        stats=_Extended();_ok(k.QueryInformationJobObject(job,9,ctypes.byref(stats),ctypes.sizeof(stats),None));peak=stats.PeakProcessMemoryUsed
        if exit_code==0 and (target/'RETURN.json').exists():
            record=json.loads(_read(target/'RETURN.json'))
            _require(record=={'scope':'NON_SCIENTIFIC_TOY_ONLY','body_entries':1,'loaded_scientific_modules':[]},'INVALID_TOY_RETURN')
            outcome='TOY_RETURN_VERIFIED'
        for code,name,status in [(21,'COUNTER_STOP.json','TOY_COUNTER_STOP'),(22,'IMPORT_DENIED.json','TOY_IMPORT_DENIED'),
                                 (23,'MEMORY_DENIED.json','TOY_MEMORY_DENIED'),(25,'DESCENDANT_DENIED.json','TOY_DESCENDANT_DENIED')]:
            if exit_code==code and (target/name).exists():_read(target/name);outcome=status
    except Exception as exc:
        error=type(exc).__name__+':'+str(exc)
        outcome='TOY_EXECUTION_UNKNOWN_STOP' if resumed else 'SETUP_STOPPED'
    finally:
        if pi.hProcess and k:
            state=k.WaitForSingleObject(pi.hProcess,0)
            if state!=0:
                # The one fixed toy may still be suspended or running. Stop only
                # our created process/job; no unrelated process/tree operations.
                stopped=k.TerminateJobObject(job,125) if assigned else k.TerminateProcess(pi.hProcess,125)
                cleanup=bool(stopped) and k.WaitForSingleObject(pi.hProcess,5000)==0
            if not cleanup:outcome='CLEANUP_UNCONFIRMED_STOP'
        if k:
            for handle in (pi.hThread,pi.hProcess,job):
                if handle:cleanup=bool(k.CloseHandle(handle)) and cleanup
    if not cleanup:outcome='CLEANUP_UNCONFIRMED_STOP'
    result=ToyProbeReport(intent_id,mode,outcome,pi.dwProcessId or None,exit_code,
        int(bool(pi.dwProcessId)),time.monotonic()-start,assigned and resumed,memory_bytes,int(peak),cleanup,error)
    _write(target/'RESULT.json',asdict(result))
    return result
