"""Fixed worker supervision. Neutral execution is engineering only.
Science requires the fixed repository Owner record, never caller-supplied flags.
"""
import ctypes
import csv
import base64
import io
from dataclasses import asdict
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

class WorkerBlocked(ValueError):pass
REPO=Path(__file__).absolute().parents[3]
AUTHORITY_PATH=REPO/'docs/CH5_TEMP31_SINGLE_ORIGIN_HA_AUTHORITY_CURRENT.json'
SCIENCE_ROOT=REPO.parent/'LOCAL_ONLY_TEMP31_S2_FIRST_ORIGIN_20261102'
WORKER_PATH=REPO/'validators/multi_province/temp31_first_origin_worker.py'
SUPPORT_PINS={
 'temp31_toy_supervisor.py':'61a60f431eaa5bb6cf539419788299c6cdb1fbf388e916a21d5d55833443c099',
 'temp31_execution_preflight.py':'a83905dcc8ceb1d5228f679f7be63a084efdf9269215827085c0cc60491baf75',
 'temp31_call_observer.py':'b61a4c46ac47e0e9cabdc5f82ed05ac8bcb2fd84a74b47ecec050343412fdad3',
 'temp31_dormant_assembly.py':'0aa36f017748959873546e2d2df2916b667bf107c05e4500b1606e905345a431'}
LIMITS={'worker_processes':1,'wall_seconds':120,'memory_bytes':2147483648,'origin_attempts':1,
 'initializer_calls':1,'brent_python_max':800,'brent_native_max':800,'hjb_calls':1,'hjb_linear_solves_max':100,
 'policy_calls_max':80000,'kfe_calls_max':1,'kfe_linear_solves_max':1,'aggregate_calls_max':1,
 'producer_calls':0,'other_science_calls':0,'retries':0}
FIXED_PLAN_PATH='docs/CH5_TEMP31_PRODUCTION_COMPATIBILITY_FIRST_HA_PLAN_20261102.json'
FIXED_PLAN_PIN='aea2f06db3bb05bfc3b7ea6ee29e3a46ae2e5cd9f96448ee4e843ee90d2152fc'
BASE_FIXTURE_PIN='f8efc2443a2facdcc4720ddf48866a527579623083dbb006b9ace0fd1b5c1a65'
S01_INPUT_PATH='docs/CH5_TEMP31_S01_PRICE_INPUT_20261102.json'
S02_INPUT_PATH='docs/CH5_TEMP31_S02_PRICE_INPUT_20261104.json'
S03_INPUT_PATH='docs/CH5_TEMP31_S03_PRICE_INPUT_20261105.json'
PRICE_DESIGN_PATH='docs/CH5_TEMP31_PRICE_DIAGNOSTIC_DESIGN_20261102.json'
FIXTURE_FIELDS=('context_id','province_order','origin','origin_index','entering_iteration',
 'generated_after_iteration','calendar_year','scope','state','wage','parameters','grid',
 'initializer','hjb_controls_proposed_from_annual_source')

def require(ok,code):
    if not ok:raise WorkerBlocked(code)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def safe(path):
    require(path.is_absolute() and '..' not in path.parts,'EXACT_ABSOLUTE_PATH_REQUIRED')
    for p in [path,*path.parents]:
        try:s=p.lstat()
        except FileNotFoundError:continue
        require(not p.is_symlink() and not getattr(s,'st_file_attributes',0)&0x400,'REPARSE_STOP')
def read(path):
    safe(path);b=path.stat();require(0<b.st_size<=4*1024*1024,'FILE_BOUNDARY')
    with path.open('rb') as f:
        opened=os.fstat(f.fileno());require((opened.st_dev,opened.st_ino)==(b.st_dev,b.st_ino),'FILE_CHANGED')
        raw=f.read(4*1024*1024+1)
    a=path.stat();safe(path)
    require((b.st_dev,b.st_ino,b.st_size,b.st_mtime_ns)==(a.st_dev,a.st_ino,a.st_size,a.st_mtime_ns) and len(raw)==b.st_size,'FILE_CHANGED')
    return raw
def write(path,v):
    safe(path)
    with path.open('x',encoding='utf-8') as f:json.dump(v,f,sort_keys=True);f.flush();os.fsync(f.fileno())
def support(name):
    path=REPO/'src/ch5_two_asset_hank/multi_province'/name;raw=read(path)
    require(name in SUPPORT_PINS and sha(raw)==SUPPORT_PINS[name],'SUPPORT_PIN_MISMATCH')
    key='_temp31_worker_support_'+name[:-3]+'_'+sha(raw)[:12]
    if key in sys.modules:
        m=sys.modules[key];require(getattr(m,'_pin',None)==sha(raw),'SUPPORT_NAMESPACE_CONFLICT');return m
    spec=importlib.util.spec_from_file_location(key,path);m=importlib.util.module_from_spec(spec);m._pin=sha(raw);sys.modules[key]=m
    exec(compile(raw,str(path),'exec'),m.__dict__);return m

def code_pins():
    return {'worker':sha(read(WORKER_PATH)),'supervisor':sha(read(Path(__file__).absolute())),
            'support':dict(SUPPORT_PINS)}

def fixture_metadata_sha256(fixture):
    return sha(canonical({k:fixture[k] for k in FIXTURE_FIELDS}))

def fixed_price_input_path(decision):
    ref=decision.get('external_price_input')
    require(type(ref) is dict and set(ref)=={'path','point_id','sha256'}
        and type(ref['point_id']) is str and ref['point_id'] in ('S01','S02','S03')
        and ref['path']=={'S01':S01_INPUT_PATH,'S02':S02_INPUT_PATH,'S03':S03_INPUT_PATH}[ref['point_id']],
        'FIXED_PRICE_REFERENCE_REQUIRED')
    return ref['path']

def bind_fixed_price_input(base,raw,decision):
    """Bind exact S01/S02/proposed S03; execution requires a new Owner grant."""
    require(fixture_metadata_sha256(base)==BASE_FIXTURE_PIN,'BASE_FIXTURE_CHANGED')
    fixed_price_input_path(decision);ref=decision['external_price_input'];point=ref['point_id']
    require(type(raw) is bytes and sha(raw)==ref['sha256'],'EXTERNAL_PRICE_INPUT_PIN_MISMATCH')
    record=json.loads(raw)
    change={'field':'state.rah','from':.09,'to':.05} if point=='S01' else {'field':'state.rb','from':.02,'to':.015 if point=='S02' else .025}
    require(record.get('schema')=='ch5.temp31.fixed_external_price_input.v1' and record.get('point_id')==point
        and record.get('base_fixed_plan_sha256')==decision.get('fixed_plan_sha256')==FIXED_PLAN_PIN
        and record.get('base_fixture_sha256')==BASE_FIXTURE_PIN
        and record.get('design_reference')==Path(PRICE_DESIGN_PATH).name
        and record.get('design_sha256')==decision.get('price_design_sha256')
        and canonical(record.get('change'))==canonical(change),
        'FIXED_PRICE_INPUT_SCOPE_MISMATCH')
    expected=json.loads(canonical(base));expected['state']['rah']=.05
    if point in ('S02','S03'):
        require(canonical(record.get('comparison_input'))==canonical({
            'path':S01_INPUT_PATH,'point_id':'S01',
            'sha256':'a5178cbf9d74df7f9eebd0e2cd51f7e1dfcd0baf6e52db1c0a92c3676f584776',
            'fixture_sha256':'3722cd0883d495bc774d9bd780efd806d1c4d9648fb585a3bf37dda1a17f9862'}),
            point+'_COMPARISON_BINDING_MISMATCH')
        expected['state']['rb']=.015 if point=='S02' else .025
    require(canonical(record.get('fixture'))==canonical(expected),'UNAPPROVED_PRICE_OR_FIXTURE_CHANGE')
    pin=fixture_metadata_sha256(expected)
    require(record.get('fixture_metadata_sha256')==decision.get('fixture_sha256')==pin,'PRICE_FIXTURE_PIN_MISMATCH')
    return record['fixture']

def fixed_scientific_fixture(decision):
    raw=read(REPO/FIXED_PLAN_PATH)
    require(sha(raw)==decision.get('fixed_plan_sha256')==FIXED_PLAN_PIN,'FIXED_PLAN_CHANGED')
    base=json.loads(raw)['first_origin_ha_proposal']
    if decision.get('external_price_input') is None:
        require(fixture_metadata_sha256(base)==decision.get('fixture_sha256')==BASE_FIXTURE_PIN,'BASE_FIXTURE_PIN_MISMATCH')
        return base
    require(sha(read(REPO/PRICE_DESIGN_PATH))==decision.get('price_design_sha256'),'PRICE_DESIGN_CHANGED')
    return bind_fixed_price_input(base,read(REPO/fixed_price_input_path(decision)),decision)

def distribution_runtime_pins(directory,record_raw,name):
    """Hash a bounded named subset from RECORD, not a directory traversal."""
    rows=list(csv.reader(io.StringIO(record_raw.decode('utf-8'))));selected=[]
    for row in rows:
        if len(row)!=3:raise WorkerBlocked('INVALID_DISTRIBUTION_RECORD')
        rel,digest,size=row
        required=(rel in {name+'/__init__.py','scipy/optimize/_zeros_py.py','scipy/sparse/linalg/_dsolve/linsolve.py'}
          or (name=='numpy' and rel.startswith('numpy/_core/_multiarray_umath.') and rel.endswith('.pyd'))
          or (name=='scipy' and rel.startswith(('scipy/optimize/_zeros.','scipy/sparse/linalg/_dsolve/_superlu.')) and rel.endswith('.pyd'))
          or (rel.startswith(name+'.libs/') and rel.endswith('.dll')))
        if not required:continue
        require('..' not in Path(rel).parts and not Path(rel).is_absolute() and ':' not in rel,'DISTRIBUTION_PATH_ESCAPE')
        path=directory.parent/rel;safe(path);st=path.stat();require(0<st.st_size<=128*1024*1024,'RUNTIME_FILE_SIZE_LIMIT')
        h=hashlib.sha256()
        with path.open('rb') as f:
            for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
        after=path.stat();require((st.st_size,st.st_mtime_ns,st.st_ino)==(after.st_size,after.st_mtime_ns,after.st_ino),'RUNTIME_FILE_CHANGED')
        require(digest.startswith('sha256=') and base64.urlsafe_b64encode(h.digest()).decode().rstrip('=')==digest[7:]
                and size.isdigit() and int(size)==st.st_size,'RUNTIME_RECORD_HASH_MISMATCH')
        selected.append({'path':rel,'bytes':st.st_size,'sha256':h.hexdigest()})
    wanted=2 if name=='numpy' else 5
    require(len(selected)>=wanted,'REQUIRED_RUNTIME_FILES_MISSING')
    return selected

def inspect_environment_metadata():
    """Read exact Python/NumPy/SciPy distribution metadata; do not import them."""
    rows=[];roots=set()
    for name in ('numpy','scipy'):
        d=importlib.metadata.distribution(name);directory=Path(d._path)
        require(directory.is_absolute() and directory.is_dir(),'FILESYSTEM_DISTRIBUTION_REQUIRED')
        files={}
        for f in ('METADATA','WHEEL','RECORD'):
            raw=read(directory/f);files[f]={'bytes':len(raw),'sha256':sha(raw)}
        roots.add(str(directory.parent));rows.append({'name':name,'version':d.version,'metadata':files,'selected_runtime_files':distribution_runtime_pins(directory,read(directory/'RECORD'),name)})
    require(len(roots)==1,'DISTRIBUTION_ROOTS_DIFFER')
    snapshot={'schema':'ch5.temp31.environment_metadata.v1','python_version':sys.version,
      'python_executable':sys.executable,'python_executable_sha256':sha(read(Path(sys.executable))),
      'cache_tag':sys.implementation.cache_tag,'site_packages':next(iter(roots)),
      'distributions':rows,'thread_environment':{k:os.environ.get(k) for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS')},'scientific_imports_performed':False,'runtime_qualification':False}
    return {'snapshot':snapshot,'sha256':sha(canonical(snapshot))}

def require_owner_authority():
    require(AUTHORITY_PATH.is_file(),'OWNER_AUTHORITY_RECORD_ABSENT')
    current=json.loads(read(AUTHORITY_PATH))
    require(current.get('status')=='OWNER_APPROVED_FINITE_S2_DIAGNOSTIC'
            and current.get('owner_approved') is True,'OWNER_HA_NOT_AUTHORIZED')
    name=current.get('decision_record')
    require(type(name) is str and re.fullmatch(r'CH5_TEMP31_S2_OWNER_DECISION_[0-9_]+\.json',name),'OWNER_DECISION_REFERENCE_REQUIRED')
    raw=read(REPO/'docs'/name);require(sha(raw)==current.get('decision_sha256'),'OWNER_DECISION_PIN_MISMATCH')
    d=json.loads(raw)
    require(d.get('decision_type')=='NEW_FINITE_HA_DIAGNOSTIC' and d.get('action')=='RUN_TEMP31_FIRST_ORIGIN_HA'
        and type(d.get('owner_exact_statement')) is str and d['owner_exact_statement'].strip()
        and type(d.get('limits')) is dict and set(d['limits'])==set(LIMITS)
        and all(type(d['limits'][k]) is int and d['limits'][k]==v for k,v in LIMITS.items()),'OWNER_DECISION_SCOPE_MISMATCH')
    proposal=current.get('proposal');require(type(proposal) is dict,'OWNER_PROPOSAL_BINDING_REQUIRED')
    require(all(d.get(k)==proposal.get(k) and proposal.get(k) is not None for k in
        ('code_pins','environment_sha256','fixture_sha256','source_bundle_sha256')),'OWNER_PROPOSAL_BINDING_MISMATCH')
    require(canonical(d.get('external_price_input'))==canonical(proposal.get('external_price_input'))
        and d.get('price_design_sha256')==proposal.get('price_design_sha256'),'OWNER_PRICE_REFERENCE_MISMATCH')
    require(all(d.get(k) is False for k in ('auto_next','scientific_acceptance','consumer_ready','Results')),'OWNER_DECISION_ACCEPTANCE_ESCALATION')
    return d,sha(raw)

def launch_worker(evidence_root,intent_id,*,mode='neutral',case='return',wall_seconds=120,memory_bytes=2147483648):
    require(mode in ('neutral','science') and type(mode) is str,'FIXED_WORKER_MODE_REQUIRED')
    decision=None;decision_sha=None
    if mode=='science':decision,decision_sha=require_owner_authority()
    require(type(intent_id) is str and re.fullmatch('[a-z][a-z0-9_]{0,80}',intent_id),'INVALID_INTENT')
    require(type(wall_seconds) in (int,float) and math.isfinite(wall_seconds) and .1<=wall_seconds<=120,'WALL_LIMIT')
    require(type(memory_bytes) is int and 64*1024*1024<=memory_bytes<=2147483648,'MEMORY_LIMIT')
    require(case in ('return','nonconverged','timeout','memory','crash','duplicate') and type(case) is str,'FIXED_NEUTRAL_CASE_REQUIRED')
    if case=='memory':require(memory_bytes<=128*1024*1024,'NEUTRAL_ALLOCATION_TEST_LIMIT')
    root=Path(evidence_root);safe(root);require(root.is_dir() and root!=REPO and REPO not in root.parents,'PRIVATE_EVIDENCE_ROOT_REQUIRED')
    pins=code_pins();environment=inspect_environment_metadata() if mode=='science' else None
    if mode=='science':
        require(root==SCIENCE_ROOT and intent_id==decision.get('intent_id') and case=='return','SCIENCE_INTENT_BOUNDARY')
        require(wall_seconds==120 and memory_bytes==2147483648,'SCIENCE_LIMITS_CHANGED')
        require(pins==decision.get('code_pins') and environment['sha256']==decision.get('environment_sha256'),'SCIENCE_CODE_ENV_BINDING_MISMATCH')
        fixed_scientific_fixture(decision)
    target=root/intent_id;safe(target);require(not target.exists(),'INTENT_ALREADY_SPENT')
    try:target.mkdir(exist_ok=False)
    except FileExistsError as exc:raise WorkerBlocked('INTENT_ALREADY_SPENT') from exc
    manifest={'schema':'ch5.temp31.worker_manifest.v1','mode':mode,'case':case,'intent_id':intent_id,
        'code_pins':pins,'wall_seconds':wall_seconds,'memory_bytes':memory_bytes,'environment':environment,
        'owner_decision_sha256':decision_sha,'limits':dict(LIMITS),'scientific_acceptance':False,
        'external_price_input':decision.get('external_price_input') if decision else None}
    write(target/'CLAIM.json',manifest);manifest_sha=sha(read(target/'CLAIM.json'))
    native=support('temp31_toy_supervisor.py');k=None;job=None;pi=native._Process();assigned=False;resumed=False
    outcome='SETUP_STOPPED';error=None;exit_code=None;peak=0;cleanup=True;start=time.monotonic()
    try:
        k=native._kernel();job_name='Local\\CH5_TEMP31_'+os.urandom(16).hex()
        job=k.CreateJobObjectW(None,job_name);native._ok(job)
        require(ctypes.get_last_error()!=183,'JOB_NAME_ALREADY_EXISTS')
        flags=0x8|0x100|0x2000;info=native._Extended();info.BasicLimitInformation.LimitFlags=flags
        info.BasicLimitInformation.ActiveProcessLimit=1;info.ProcessMemoryLimit=memory_bytes
        native._ok(k.SetInformationJobObject(job,9,ctypes.byref(info),ctypes.sizeof(info)))
        check=native._Extended();native._ok(k.QueryInformationJobObject(job,9,ctypes.byref(check),ctypes.sizeof(check),None))
        require(check.BasicLimitInformation.LimitFlags==flags and check.BasicLimitInformation.ActiveProcessLimit==1
             and check.ProcessMemoryLimit==memory_bytes,'LIMIT_READBACK_FAILED')
        command=subprocess.list2cmdline([sys.executable,'-I','-S','-B','-X','utf8',str(WORKER_PATH),str(target),manifest_sha])
        si=native._Startup();si.cb=ctypes.sizeof(si)
        native._ok(k.CreateProcessW(sys.executable,ctypes.create_unicode_buffer(command),None,None,False,0x4|0x08000000,None,str(target),ctypes.byref(si),ctypes.byref(pi)))
        native._ok(k.AssignProcessToJobObject(job,pi.hProcess));assigned=True
        write(target/'PRE_RESUME_JOB.json',{'pid':pi.dwProcessId,'parent_pid':os.getpid(),'job_assigned':True,
            'created_suspended':True,'job_name':job_name,'flags':flags,'active_process_limit':1,'memory_bytes':memory_bytes,'manifest_sha256':manifest_sha})
        require(time.monotonic()-start<wall_seconds,'PRE_RESUME_TIMEOUT')
        previous=k.ResumeThread(pi.hThread);resumed=previous!=0xFFFFFFFF;require(previous==1,'RESUME_UNKNOWN')
        wait=k.WaitForSingleObject(pi.hProcess,max(1,math.ceil((wall_seconds-time.monotonic()+start)*1000)))
        if wait==0x102:
            outcome='TIMEOUT_STOP';native._ok(k.TerminateJobObject(job,124));require(k.WaitForSingleObject(pi.hProcess,5000)==0,'TERMINATION_UNCONFIRMED')
        else:require(wait==0,'WAIT_UNKNOWN');outcome='EXIT_WITHOUT_RETURN'
        ec=ctypes.c_ulong();native._ok(k.GetExitCodeProcess(pi.hProcess,ctypes.byref(ec)));exit_code=ec.value
        stats=native._Extended();native._ok(k.QueryInformationJobObject(job,9,ctypes.byref(stats),ctypes.sizeof(stats),None));peak=int(stats.PeakProcessMemoryUsed)
        if (target/'WORKER_RESULT.json').exists():
            record=json.loads(read(target/'WORKER_RESULT.json'))
            require(record.get('pid')==pi.dwProcessId and record.get('manifest_sha256')==manifest_sha
                    and record.get('mode')==mode and record.get('scientific_acceptance') is False,'WORKER_RETURN_BINDING_MISMATCH')
            if exit_code==0 and record.get('status')=='RETURNED':
                child=json.loads(read(target/'CHILD_JOB_LIMITS.json'))
                require(child.get('pid')==pi.dwProcessId and child.get('manifest_sha256')==manifest_sha
                    and child.get('actual_job_membership') is True and child.get('flags')==flags
                    and type(child.get('active_process_limit')) is int and child['active_process_limit']==1
                    and child.get('memory_bytes')==memory_bytes,'CHILD_LIMIT_RETURN_MISMATCH')
                outcome='RETURN_VERIFIED'
        if (target/'WORKER_STOP.json').exists() and exit_code!=0:outcome='WORKER_STOP_RECORDED'
    except BaseException as exc:
        error=type(exc).__name__+':'+str(exc);outcome='EXECUTION_UNKNOWN_STOP' if resumed else 'SETUP_STOPPED'
    finally:
        if k and pi.hProcess and k.WaitForSingleObject(pi.hProcess,0)!=0:
            stopped=k.TerminateJobObject(job,125) if assigned else k.TerminateProcess(pi.hProcess,125)
            cleanup=bool(stopped) and k.WaitForSingleObject(pi.hProcess,5000)==0
        if k:
            for handle in (pi.hThread,pi.hProcess,job):
                if handle:cleanup=bool(k.CloseHandle(handle)) and cleanup
    if not cleanup:outcome='TERMINATION_OR_HANDLE_CLOSE_UNCONFIRMED'
    result={'intent_id':intent_id,'mode':mode,'case':case,'outcome':outcome,'exit_code':exit_code,
        'pid':pi.dwProcessId or None,'processes_started':int(bool(pi.dwProcessId)),
        'job_assigned_before_resume':assigned and resumed,'cleanup_verified':cleanup,
        'elapsed_seconds':time.monotonic()-start,'peak_process_commit_bytes':peak,
        'memory_limit_bytes':memory_bytes,'wall_seconds':wall_seconds,'error':error,
        'scientific_run_authorized':mode=='science','scientific_acceptance':False,'consumer_ready':False,'Results':False}
    write(target/'SUPERVISOR_RESULT.json',result);return result
