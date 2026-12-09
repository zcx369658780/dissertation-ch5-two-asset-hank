"""Pinned compile-only HA catalog, neutral fixture assembly, and unbound grant checks.

This build has no scientific dispatch branch. run_first_origin_ha always stops
before I/O. Matching a grant declaration is never Owner approval or activation.
"""
from dataclasses import asdict, dataclass
import hashlib
import importlib.machinery
import importlib.util
import json
import marshal
import os
from pathlib import Path
import re
import stat
import sys
import types

class AssemblyBlocked(ValueError):pass

def _require(ok,code):
    if not ok:raise AssemblyBlocked(code)

def _sha(raw):return hashlib.sha256(raw).hexdigest()
def _canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def _digest(v,n=64):_require(type(v) is str and re.fullmatch('[0-9a-f]{'+str(n)+'}',v),'INVALID_PIN')
def _safe(p):
    _require(p.is_absolute() and '..' not in p.parts,'ABSOLUTE_EXACT_PATH_REQUIRED')
    for a in [p,*p.parents]:
        try:s=a.lstat()
        except FileNotFoundError:continue
        _require(not stat.S_ISLNK(s.st_mode) and not getattr(s,'st_file_attributes',0)&0x400,'REPARSE_STOP')
def _read(p):
    _safe(p);before=p.lstat()
    _require(stat.S_ISREG(before.st_mode) and 0<before.st_size<=2*1024*1024,'FILE_BOUNDARY')
    with p.open('rb') as f:
        opened=os.fstat(f.fileno());_require((opened.st_dev,opened.st_ino)==(before.st_dev,before.st_ino),'FILE_CHANGED')
        raw=f.read(2*1024*1024+1)
    after=p.lstat();_safe(p)
    _require((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)==
             (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns) and len(raw)==before.st_size,'FILE_CHANGED')
    return raw

def _json(raw):
    def pairs(rows):
        d={}
        for k,v in rows:_require(k not in d,'DUPLICATE_JSON_KEY');d[k]=v
        return d
    def reject(_):raise AssemblyBlocked('NONFINITE_JSON')
    try:return json.loads(raw.decode('utf-8'),object_pairs_hook=pairs,parse_constant=reject)
    except (ValueError,UnicodeError,RecursionError) as exc:raise AssemblyBlocked('INVALID_JSON') from exc

REPO=Path(__file__).absolute().parents[3]
FIXED_PLAN_SHA256='aea2f06db3bb05bfc3b7ea6ee29e3a46ae2e5cd9f96448ee4e843ee90d2152fc'
FIXED_PLAN_BYTES=31241
E1_SHA256='a83905dcc8ceb1d5228f679f7be63a084efdf9269215827085c0cc60491baf75'
OBSERVER_SHA256='b61a4c46ac47e0e9cabdc5f82ed05ac8bcb2fd84a74b47ecec050343412fdad3'
MODULE_PATHS=(
 'src/ch5_two_asset_hank/contracts.py','src/ch5_two_asset_hank/matlab_faithful_operator.py',
 'src/ch5_two_asset_hank/multi_province/temp31_worksite_tax.py',
 'src/ch5_two_asset_hank/multi_province/temp31_ha_wage_debug.py',
 'src/ch5_two_asset_hank/multi_province/temp31_ha_taxfree_bootstrap.py',
 'src/ch5_two_asset_hank/temp31_netwage_economics.py',
 'src/ch5_two_asset_hank/multi_province/temp31_asset_return_initializer.py',
 'src/ch5_two_asset_hank/temp31_netwage_policy.py','src/ch5_two_asset_hank/temp31_netwage_hjb.py',
 'src/ch5_two_asset_hank/matlab_faithful_kfe.py','exports/matlab_faithful_two_asset_ha.py')
FIXTURES=(('temp31_neutral_inputs','612797117a2e6d9c07c7f33df1232d68a086a72f39197b24c0a2a4fb14e8f9ce'),
          ('temp31_neutral_pipeline','c2811f95a99575a04694491bf684e57adb66f290f792db906d0f9b4f85d91dd2'))

def _helper(name,sha):
    path=REPO/'src/ch5_two_asset_hank/multi_province'/('temp31_'+name+'.py')
    raw=_read(path);_require(_sha(raw)==sha,'ENGINEERING_HELPER_PIN_MISMATCH')
    key='_temp31_engineering_'+name+'_'+sha[:12]
    if key in sys.modules:
        m=sys.modules[key];_require(getattr(m,'__engineering_sha256__',None)==sha,'ENGINEERING_NAMESPACE_CONFLICT');return m
    spec=importlib.util.spec_from_file_location(key,path);m=importlib.util.module_from_spec(spec)
    m.__engineering_sha256__=sha;sys.modules[key]=m
    exec(compile(raw,str(path),'exec'),m.__dict__)
    return m

def _report(cls,**values):
    r=object.__new__(cls)
    for name,f in cls.__dataclass_fields__.items():object.__setattr__(r,name,values[name] if name in values else f.default)
    return r

@dataclass(frozen=True)
class CompiledModuleMetadata:
    path:str
    sha256:str
    git_blob:str
    byte_count:int
    symbol_fingerprints:tuple[tuple[str,int,str],...]

@dataclass(frozen=True,init=False)
class AssemblyCatalog:
    plan_sha256:str
    source_head_recorded_in_plan:str
    fixture_metadata_sha256:str
    driver_sha256:str
    modules:tuple[CompiledModuleMetadata,...]
    catalog_sha256:str
    status:str='PINNED_SOURCE_BYTES_AND_COMPILE_ONLY'
    scientific_modules_executed:int=0
    scientific_run_authorized:bool=False
    runtime_ready_for_ha:bool=False
    scientific_acceptance:bool=False
    def __init__(self,*a,**kw):raise AssemblyBlocked('CATALOG_FACTORY_REQUIRED')

def catalog_fixed_sources(plan_bytes:bytes)->AssemblyCatalog:
    """Read the exact historical 11-source allowlist and compile; never exec it."""
    _require(type(plan_bytes) is bytes and len(plan_bytes)==FIXED_PLAN_BYTES
             and _sha(plan_bytes)==FIXED_PLAN_SHA256,'FIXED_PLAN_PIN_MISMATCH')
    e1=_helper('execution_preflight',E1_SHA256)
    p=e1.inspect_preexecution_plan(plan_bytes,e1.PlanPin(FIXED_PLAN_SHA256,FIXED_PLAN_BYTES))
    _require(tuple(x.path for x in p.module_pins)==MODULE_PATHS,'MODULE_ALLOWLIST_MISMATCH')
    records=[]
    def symbols(code):
        out=[]
        for c in code.co_consts:
            if type(c) is types.CodeType:
                out.append((c.co_qualname,c.co_firstlineno,_sha(marshal.dumps(c))))
                out.extend(symbols(c))
        return out
    for pin in p.module_pins:
        path=REPO/pin.path;raw=_read(path)
        blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
        _require(len(raw)==pin.byte_count and _sha(raw)==pin.sha256 and blob==pin.git_blob,'SOURCE_BYTES_PIN_MISMATCH')
        code=compile(raw,str(path),'exec',dont_inherit=True)
        records.append(CompiledModuleMetadata(pin.path,pin.sha256,pin.git_blob,len(raw),tuple(symbols(code))))
    identity=_sha(_canonical([asdict(x) for x in records]))
    return _report(AssemblyCatalog,plan_sha256=FIXED_PLAN_SHA256,source_head_recorded_in_plan=p.source_head,
        fixture_metadata_sha256=p.fixture_metadata_sha256,driver_sha256=_sha(_read(Path(__file__).absolute())),
        modules=tuple(records),catalog_sha256=identity)

@dataclass(frozen=True)
class GrantExpectation:
    declaration_sha256:str
    byte_count:int
    owner_decision_commit:str
    intent_id:str
    environment_sha256:str
    def __post_init__(self):
        _digest(self.declaration_sha256);_digest(self.owner_decision_commit,40);_digest(self.environment_sha256)
        _require(type(self.byte_count) is int and 0<self.byte_count<=65536,'INVALID_PIN')
        _require(type(self.intent_id) is str and re.fullmatch('[A-Za-z0-9_-]{1,100}',self.intent_id),'INVALID_INTENT')

@dataclass(frozen=True,init=False)
class GrantDeclarationReport:
    declaration_sha256:str
    intent_id:str
    bindings_match:bool=True
    status:str='DECLARATION_MATCH_ONLY_NOT_OWNER_AUTHORITY'
    owner_decision_verified:bool=False
    owner_authority_bound:bool=False
    scientific_run_authorized:bool=False
    runtime_ready_for_ha:bool=False
    def __init__(self,*a,**kw):raise AssemblyBlocked('GRANT_REPORT_FACTORY_REQUIRED')

GRANT_LIMITS={'worker_processes':1,'wall_seconds':120,'memory_bytes':2147483648,'origin_attempts':1,
 'initializer_calls':1,'brent_python_max':800,'brent_native_max':800,'hjb_calls':1,'hjb_linear_solves_max':100,
 'policy_calls_max':80000,'kfe_calls_max':1,'kfe_linear_solves_max':1,'aggregate_calls_max':1,
 'producer_calls':0,'other_science_calls':0,'retries':0}

def inspect_grant_declaration(raw,expected,catalog):
    """Validate only declaration bindings. No actual Owner decision is bound here."""
    _require(type(expected) is GrantExpectation and type(catalog) is AssemblyCatalog,'EXACT_BINDINGS_REQUIRED')
    _require(type(raw) is bytes and len(raw)==expected.byte_count and _sha(raw)==expected.declaration_sha256,'GRANT_PIN_MISMATCH')
    g=_json(raw)
    _require(type(g) is dict and set(g)=={'schema','issuer','owner_decision_commit','intent_id','scope','plan_sha256',
       'catalog_sha256','fixture_sha256','driver_sha256','environment_sha256','limits','auto_next',
       'consumer_ready','scientific_acceptance'},'GRANT_FIELDS_MISMATCH')
    _require(g['schema']=='ch5.temp31.owner_run_grant.declaration.v1' and g['issuer']=='OWNER'
       and g['scope']=='FIRST_ORIGIN_SYNTHETIC_HA_ONLY','GRANT_SCOPE_MISMATCH')
    _require(g['owner_decision_commit']==expected.owner_decision_commit and g['intent_id']==expected.intent_id
       and g['environment_sha256']==expected.environment_sha256,'GRANT_EXPECTATION_MISMATCH')
    _require(g['plan_sha256']==catalog.plan_sha256 and g['catalog_sha256']==catalog.catalog_sha256
       and g['fixture_sha256']==catalog.fixture_metadata_sha256 and g['driver_sha256']==catalog.driver_sha256,'GRANT_SOURCE_INPUT_BINDING_MISMATCH')
    limits=g['limits']
    _require(type(limits) is dict and set(limits)==set(GRANT_LIMITS)
       and all(type(limits[k]) is int and limits[k]==v for k,v in GRANT_LIMITS.items()),'GRANT_LIMIT_MISMATCH')
    _require(all(g[k] is False for k in ('auto_next','consumer_ready','scientific_acceptance')),'GRANT_ACCEPTANCE_ESCALATION')
    return _report(GrantDeclarationReport,declaration_sha256=expected.declaration_sha256,intent_id=expected.intent_id)

def run_first_origin_ha(*args,**claims):
    """Hard-disabled before all reads/imports; no bool/JSON/env switch can enable."""
    raise AssemblyBlocked('OWNER_HA_AUTHORITY_UNBOUND__SCIENTIFIC_DISPATCH_NOT_IMPLEMENTED')

def _write_meta(path,value):
    _safe(path)
    with path.open('x',encoding='utf-8') as f:
        json.dump(value,f,sort_keys=True);f.flush();os.fsync(f.fileno())

def exercise_neutral_assembly(evidence_root,intent_id):
    """Only these fixed neutral files are executable; claim precedes module exec."""
    _require(type(intent_id) is str and re.fullmatch('[a-z][a-z0-9_]{0,80}',intent_id),'INVALID_FIXTURE_INTENT')
    root=Path(evidence_root);_safe(root);_require(root.is_dir() and root!=REPO and REPO not in root.parents,'PRIVATE_EVIDENCE_ROOT_REQUIRED')
    target=root/intent_id;_safe(target);_require(not target.exists(),'FIXTURE_INTENT_ALREADY_EXISTS')
    namespace='_temp31_neutral_'+intent_id
    names=[namespace]+[namespace+'.'+n for n,_ in FIXTURES]
    _require(not any(n in sys.modules for n in names),'FIXTURE_NAMESPACE_CONFLICT')
    try:target.mkdir(exist_ok=False)
    except FileExistsError as exc:raise AssemblyBlocked('FIXTURE_INTENT_ALREADY_EXISTS') from exc
    _write_meta(target/'CLAIM.json',{'scope':'NEUTRAL_ASSEMBLY_ONLY','intent_id':intent_id,
        'observer_sha256':OBSERVER_SHA256,'fixtures':list(FIXTURES)})
    try:
        obs=_helper('call_observer',OBSERVER_SHA256)
        prepared=[]
        for name,sha in FIXTURES:
            path=REPO/'tests/fixtures'/(name+'.py');raw=_read(path);_require(_sha(raw)==sha,'FIXTURE_PIN_MISMATCH')
            prepared.append((name,path,compile(raw,str(path),'exec')))
        package=types.ModuleType(namespace);package.__path__=[]
        package.__spec__=importlib.machinery.ModuleSpec(namespace,loader=None,is_package=True)
        sys.modules[namespace]=package
        for name,path,code in prepared:
            full=namespace+'.'+name;module=types.ModuleType(full);module.__file__=str(path);module.__package__=namespace
            module.__spec__=importlib.util.spec_from_file_location(full,path);sys.modules[full]=module
            exec(code,module.__dict__)
        pipeline=sys.modules[namespace+'.temp31_neutral_pipeline']
        phases=('seed','hjb','kfe','aggregate')
        bindings=tuple(obs.PythonBinding(p,getattr(pipeline,p),1,p,True) for p in phases)
        observer=obs.CallObserver(str(target),'calls',bindings,(),phases=phases)
        log=[]
        with observer:
            token=observer.invoke(pipeline.seed,log)
            for p in phases[1:]:observer.advance(p);token=observer.invoke(getattr(pipeline,p),token,log)
        _require(token.label=='done','NEUTRAL_ASSEMBLY_RETURN_MISMATCH')
        result={'status':'NEUTRAL_ASSEMBLY_COMPLETE','events':log,'observation':observer.snapshot(),
            'source_modules_executed':['tests/fixtures/'+n+'.py' for n,_ in FIXTURES],
            'scientific_modules_executed':0,'scientific_run_authorized':False,'runtime_ready_for_ha':False}
        _write_meta(target/'ASSEMBLY_RESULT.json',result)
        return result
    except BaseException as exc:
        _write_meta(target/'ASSEMBLY_STOP.json',{'status':'STOP_UNKNOWN_OR_FAILED_NO_RETRY',
            'exception_type':type(exc).__name__,'scientific_run_authorized':False})
        raise
