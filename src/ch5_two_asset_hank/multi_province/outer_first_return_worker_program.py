"""Sealed child composition: bootstrap handoff -> copies -> original HA -> receipt.

Public entry stays closed. OS startup is reachable only by the private capsule
generated for a concrete parent package; tests inject an opaque backend and
in-memory channel. No scientific value, grid or solver control is supplied here.
"""


def main(argv=None):
    raise ValueError('FIRST_RETURN_WORKER_PROGRAM_RUNTIME_NOT_ADMITTED')


if __name__=='__main__':main()

import base64
import ctypes
from ctypes import wintypes as w
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import time

def _need(ok,reason):
    if not ok:raise ValueError(reason)

def _sha(raw):return hashlib.sha256(raw).hexdigest()

def _canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()

def _decode(text,cap):
    _need(type(text) is str and len(text)<=4*((cap+2)//3),'BOUNDED_WORKER_PROGRAM_INPUT_REQUIRED')
    raw=base64.b64decode(text,validate=True)
    _need(0<len(raw)<=cap,'BOUNDED_WORKER_PROGRAM_INPUT_REQUIRED');return raw


class _LazyOriginalBackend:
    def __init__(self,prepared):
        self.prepared,self.actual=prepared,None
        executor=prepared._state['session_module'].attempts.policy.executor
        for name in executor.PHASES:
            def call(request,*args,_name=name):
                _need(self.actual is not None,'ORIGINAL_BACKEND_NOT_PREPARED')
                return getattr(self.actual,_name)(request,*args)
            setattr(self,name,call)
    def prepare(self,request):
        _need(self.actual is None,'ORIGINAL_BACKEND_SINGLE_USE')
        r=self.prepared.session.worker_entry.roots
        executor=self.prepared._state['session_module'].attempts.policy.executor
        self.actual=executor._OriginalHABackend(r['modules'],r['np'],r['grid'],r['params'],r['numerics'],r['binding'],
            source_root=self.prepared.session.worker_entry.source_guard.root,
            expected_consumer_manifest_sha256=_sha(r['binding'].consumer_manifest))
        return self.actual.prepare(request)
    def check_identity(self):
        _need(self.actual is not None,'ORIGINAL_BACKEND_NOT_PREPARED');return self.actual.check_identity()


def _run_child_program(handoff, *, client, startup, files, external_modules, sample_factory, backend_factory):
    """Private composition with mandatory explicit factories; never issue claims."""
    _need(callable(sample_factory) and callable(backend_factory),'EXPLICIT_WORKER_PROGRAM_FACTORIES_REQUIRED')
    prepared=None
    try:
        boot=client.boot;binding=boot['bindings'];entry=boot['entry']
        _need(type(handoff) is dict and _sha(handoff['parent_context_raw'])==binding['context_sha256']
              and _sha(handoff['contract_raw'])==binding['contract_sha256']
              and _sha(handoff['decision_raw'])==binding['decision_sha256']
              and _sha(handoff['fixed_attempt_raw'])==binding['fixed_attempt_sha256']
              and _sha(handoff['capsule_attempt_raw'])==binding['capsule_attempt_sha256'],
              'PARENT_PROGRAM_HANDOFF_RECORD_CHANGED')
        _need(type(entry) is dict and set(entry)=={'schema','startup_packet_b64','worker_declaration_b64','capsule_b64',
                  'file_manifest_b64','namespace','dependency_config'} and entry['schema']=='CH5_LIGHT_WORKER_PROGRAM_ENTRY_V1',
                  'EXACT_WORKER_PROGRAM_ENTRY_REQUIRED')
        packet=_decode(entry['startup_packet_b64'],4*1024*1024)
        declaration=_decode(entry['worker_declaration_b64'],1024*1024);capsule=_decode(entry['capsule_b64'],2*1024*1024)
        manifest=_decode(entry['file_manifest_b64'],1024*1024)
        _need(_sha(packet)==binding['startup_packet_sha256'] and _sha(declaration)==binding['worker_declaration_sha256']
              and _sha(capsule)==binding['capsule_sha256'] and _sha(manifest)==boot['file_manifest_sha256']
              and _sha(handoff['allocation_raw'])==binding['output_allocation_sha256'], 'WORKER_PROGRAM_COMPONENT_PIN_CHANGED')
        local_files=files.restore_local_trial_files(manifest,expected_sha256=boot['file_manifest_sha256'],
            expected_contract_sha256=binding['contract_sha256'],max_copy_bytes=4*1024*1024)
        prepared=startup._prepare_startup_entry(packet,expected_sha256=binding['startup_packet_sha256'],
            contract_raw=handoff['contract_raw'],expected_contract_sha256=binding['contract_sha256'],
            worker_declaration_raw=declaration,capsule_raw=capsule,allocation_raw=handoff['allocation_raw'],
            external_modules=external_modules,namespace=entry['namespace'])
        _need(json.loads(prepared.session.contract.contract_json)['counter_identity']==binding['counter_identity'],
              'WORKER_PROGRAM_COUNTER_IDENTITY_CHANGED')
        samples=sample_factory(prepared,client.deadline_ns)
        backend=backend_factory(prepared)
        result=startup._dispatch_startup_entry(prepared,handoff,expected_context_sha256=binding['context_sha256'],
            evidence_port=client,sample_provider=samples,backend=backend,local_files=local_files)
        raw=_canonical(dict(schema='CH5_FIRST_RETURN_CHILD_RESULT_V1',artifact_sha256=result.output.artifact_sha256,
            counter_receipt_b64=base64.b64encode(result.counter_snapshot.receipt_json).decode(),
            file_audit=local_files.snapshot(),startup_snapshot=prepared.snapshot(),
            runtime_admitted=False,scientific_acceptance=False,Results=False,REAL_GE=False))
        return client.finish(raw)
    except BaseException as error:
        client.fail(error)
        raise


def build_child_capsule_source(support):
    """Pin complete support files in a stdlib capsule; no module is executed now."""
    _need(type(support) is dict and set(support)=={'program','startup','files','pipe','channel'},
          'EXACT_WORKER_CAPSULE_SUPPORT_SET_REQUIRED')
    for row in support.values():
        _need(type(row) is dict and set(row)=={'path','bytes','sha256'} and Path(row['path']).is_absolute()
              and type(row['bytes']) is int and 0<row['bytes']<=1024*1024
              and re.fullmatch('[0-9a-f]{64}',row['sha256']), 'PINNED_WORKER_CAPSULE_SUPPORT_REQUIRED')
    header="import json\n_SUPPORT=json.loads("+repr(_canonical(support).decode())+")\n"
    loader=r'''
import hashlib,importlib.util,os,stat,sys
from pathlib import Path
_h=globals().get('CH5_FIRST_RETURN_BOOTSTRAP_CONTEXT')
if type(_h) is not dict:raise ValueError('VERIFIED_FIRST_RETURN_BOOTSTRAP_REQUIRED')
_raws={}
for _role,_row in _SUPPORT.items():
 _p=Path(_row['path'])
 for _a in (_p,*_p.parents):
  _s=_a.lstat()
  if stat.S_ISLNK(_s.st_mode) or getattr(_s,'st_file_attributes',0)&1024:raise ValueError('CAPSULE_SUPPORT_REPARSE_DENIED')
 _s=_p.lstat()
 if not stat.S_ISREG(_s.st_mode) or _s.st_size!=_row['bytes']:raise ValueError('CAPSULE_SUPPORT_SIZE_CHANGED')
 with _p.open('rb') as _f:
  _opened=os.fstat(_f.fileno())
  if (_opened.st_dev,_opened.st_ino)!=(_s.st_dev,_s.st_ino):raise ValueError('CAPSULE_SUPPORT_FILE_CHANGED')
  _raw=_f.read(_row['bytes']+1)
 if len(_raw)!=_row['bytes'] or hashlib.sha256(_raw).hexdigest()!=_row['sha256']:raise ValueError('CAPSULE_SUPPORT_PIN_CHANGED')
 _raws[_role]=_raw
_modules={}
for _role,_row in _SUPPORT.items():
 _name='_ch5_private_child_'+_role
 if _name in sys.modules:raise ValueError('UNUSED_CHILD_SUPPORT_NAMESPACE_REQUIRED')
 _spec=importlib.util.spec_from_file_location(_name,_row['path'])
 _m=importlib.util.module_from_spec(_spec);sys.modules[_name]=_m
 exec(compile(_raws[_role],_row['path'],'exec',dont_inherit=True,optimize=0),vars(_m));_modules[_role]=_m
_modules['program']._run_os_child(_h,_modules)
'''
    return (header+loader).encode()


def _run_os_child(handoff, modules):
    """Private future OS entry. Not called by engineering checks or public main."""
    _need(os.name=='nt','WINDOWS_PRIVATE_WORKER_REQUIRED')
    contract=json.loads(handoff['contract_raw']);limits=contract['limits']
    _need(type(limits['wall_clock_seconds']) is int and limits['wall_clock_seconds']>0,'FINITE_CHILD_CONTRACT_REQUIRED')
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.GetProcessTimes.argtypes=[w.HANDLE,*[ctypes.POINTER(w.FILETIME)]*4];kernel.GetProcessTimes.restype=w.BOOL
    creation,exit_time,kernel_time,user_time=(w.FILETIME() for _ in range(4))
    _need(kernel.GetProcessTimes(w.HANDLE(-1),ctypes.byref(creation),ctypes.byref(exit_time),
                                ctypes.byref(kernel_time),ctypes.byref(user_time)),'CHILD_PROCESS_TIMES_REQUIRED')
    created=(int(creation.dwHighDateTime)<<32)|int(creation.dwLowDateTime)
    pipe=modules['pipe']._inherited_child_endpoint(kernel,deadline_ns=time.monotonic_ns()+limits['wall_clock_seconds']*1_000_000_000,
        max_frame_bytes=4*1024*1024,max_wire_bytes=modules['pipe'].output_channel_headroom(handoff['allocation_raw']))
    environment_raw=None
    client=modules['channel'].ChildParentChannel(pipe,pid=os.getpid(),creation_time_100ns=created,parent_pid=os.getppid(),
                                               environment=lambda:environment_raw)
    sys.stdin=sys.stdout=sys.stderr=None  # protocol owns std handles; HA uses the original log budget
    try:
        return _run_configured_os_child(handoff,modules,client,limits)
    except BaseException as error:
        client.fail(error);raise


def _run_configured_os_child(handoff, modules, client, limits):
    # Dependency locations are explicit parent metadata, not site/.pth execution.
    config=client.boot['entry'].get('dependency_config')
    _need(type(config) is dict and set(config)=={'roots','names'} and type(config['roots']) is list
          and 0<len(config['roots'])<=8 and type(config['names']) is list and 0<len(config['names'])<=128
          and all(type(n) is str and re.fullmatch(r'[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*',n) for n in config['names']),
          'EXPLICIT_CHILD_DEPENDENCY_CONFIGURATION_REQUIRED')
    for root in config['roots']:
        p=Path(root)
        _need(p.is_absolute() and '..' not in p.parts,'ABSOLUTE_CHILD_DEPENDENCY_ROOT_REQUIRED')
        sys.path.insert(0,str(p))
    def audit(event,args):
        if event in ('subprocess.Popen','os.system','os.startfile','socket.connect','socket.bind','socket.getaddrinfo'):
            raise PermissionError('NO_CHILD_DESCENDANT_OR_NETWORK')
    sys.addaudithook(audit)
    external={name:importlib.import_module(name) for name in config['names']}
    environment_raw=observe_environment(external)
    client.environment=lambda:environment_raw
    def samples(prepared,deadline):
        session_module=prepared._state['session_module']
        telemetry=session_module.drivers.roots.phases.counters
        source=prepared.bundle.modules
        reader_module=next(m for n,m in source.items() if n.endswith('.outer_process_telemetry'))
        reader=reader_module._WindowsProcessReader()
        start=deadline-limits['wall_clock_seconds']*1_000_000_000
        return lambda:telemetry.CounterSample(time.monotonic_ns()-start,reader(w.HANDLE(-1).value).peak_commit_bytes)
    return _run_child_program(handoff,client=client,startup=modules['startup'],files=modules['files'],
        external_modules=external,sample_factory=samples,backend_factory=_LazyOriginalBackend)


def observe_environment(external_modules, *, thread_environment=None):
    rows=[]
    for name,module in sorted(external_modules.items()):
        path=vars(module).get('__file__')
        rows.append(dict(name=name,path=path,version=vars(module).get('__version__'),
            file_sha256=None if path is None else _sha(Path(path).read_bytes())))
    return _canonical(dict(python_executable=sys.executable,python_sha256=_sha(Path(sys.executable).read_bytes()),
        python_version=sys.version,dependencies=rows,
        thread_environment=({k:os.environ.get(k) for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS')}
                            if thread_environment is None else thread_environment)))
