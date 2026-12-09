"""Pure metadata preflight. Never grants HA authority or reads scientific payloads."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import PurePosixPath
import re
import threading

class ExecutionPreflightBlocked(ValueError):
    def __init__(self,code):
        self.code=code
        super().__init__(code)

def _require(ok,code):
    if not ok:raise ExecutionPreflightBlocked(code)

def _digest(value,size=64):
    _require(type(value) is str and len(value)==size and all(c in '0123456789abcdef' for c in value),'INVALID_PIN')

def _canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')

@dataclass(frozen=True)
class PlanPin:
    sha256:str
    byte_count:int
    def __post_init__(self):
        _digest(self.sha256)
        _require(type(self.byte_count) is int and 0<self.byte_count<=2*1024*1024,'INVALID_PIN')

@dataclass(frozen=True)
class ModulePin:
    path:str
    byte_count:int
    git_blob:str
    sha256:str
    def __post_init__(self):
        p=self.path
        _require(type(p) is str and bool(p) and not PurePosixPath(p).is_absolute()
                 and all(x not in ('','.', '..') for x in p.split('/'))
                 and ':' not in p and '\\' not in p,'INVALID_MODULE_PATH')
        _require(type(self.byte_count) is int and self.byte_count>0,'INVALID_PIN')
        _digest(self.git_blob,40);_digest(self.sha256)

@dataclass(frozen=True,init=False)
class PreexecutionPlanReport:
    plan_pin:PlanPin
    source_head:str
    module_pins:tuple[ModulePin,...]
    fixture_metadata_sha256:str
    counter_limits:tuple[tuple[str,int],...]
    classification:str='PLAN_METADATA_ONLY'
    source_bytes_verified:bool=False
    runtime_ready:bool=False
    scientific_run_authorized:bool=False
    consumer_ready:bool=False
    scientific_acceptance:bool=False
    formal_ha_accepted:bool=False
    def __init__(self,*_a,**_k):raise ExecutionPreflightBlocked('REPORT_FACTORY_REQUIRED')

CLOSED_GATES=('consumer_ready','production_binding','new_scientific_run_authorized',
              'scientific_acceptance','formal_ha_accepted','FORMAL_SOURCE_FREEZE','Results','model_activation','REAL_GE')
COUNTER_LIMITS={'origin_diagnostic_attempts':1,'initializer_array_calls':1,'brent_python_entries_max':800,
    'brent_native_calls_max':800,'hjb_entries':1,'hjb_linear_solves_max':100,'local_policy_calls_max':80000,
    'kfe_entries_max':1,'kfe_linear_solves_max':1,'aggregate_entries_max':1,'wage_producer_calls':0,
    'GE_IRF_calibration_MATLAB_real_data_calls':0,'retries':0}

def inspect_preexecution_plan(raw:bytes,expected:PlanPin)->PreexecutionPlanReport:
    """Expectations must come from a fixed independent governance delivery.

    Matching a caller-provided pin is not source/input adoption, file readback,
    scientific authorization or a capability to start a process.
    """
    _require(type(expected) is PlanPin and type(raw) is bytes,'PINNED_PLAN_BYTES_REQUIRED')
    _require(len(raw)==expected.byte_count and hashlib.sha256(raw).hexdigest()==expected.sha256,'PLAN_PIN_MISMATCH')
    def pairs(rows):
        out={}
        for k,v in rows:
            _require(k not in out,'INVALID_PLAN_JSON');out[k]=v
        return out
    def reject(_):raise ExecutionPreflightBlocked('INVALID_PLAN_JSON')
    try:
        p=json.loads(raw.decode('utf-8'),object_pairs_hook=pairs,parse_constant=reject)
        _require(type(p) is dict,'INVALID_PLAN_JSON')
        _require(p['schema_id']=='ch5.temp31.production_compatibility_and_first_origin_static_plan.v1'
          and p['status']=='STATIC_PROPOSAL_ONLY__NO_SOURCE_EDIT_OR_SCIENTIFIC_RUN_AUTHORIZATION','WRONG_PLAN_SCOPE')
        gates=p['closed_gates']
        _require(type(gates) is dict and set(gates)==set(CLOSED_GATES)
                 and all(gates[k] is False for k in CLOSED_GATES),'PLAN_GATE_ESCALATION')
        _digest(p['source_head'],40)
        h=p['first_origin_ha_proposal'];b=h['budget_proposal_not_grant']
        _require(type(h) is dict and h['status']=='NOT_AUTHORIZED__NOT_READY_TO_RUN__NO_LAUNCHER_IMPLEMENTED'
                 and h['scope']=='SYNTHETIC_NUMERICAL_GUESS_ONLY__NOT_EMPIRICAL_PROVINCE'
                 and h['formal_ha_accepted'] is False and h['strict_criteria_reference'] is None
                 and h['strict_thresholds'] is None,'WRONG_PLAN_SCOPE')
        _require(type(h['origin_index']) is int and h['origin_index']==0 and h['origin']=='A'
                 and h['province_order']==['A','B'] and type(h['entering_iteration']) is int
                 and h['entering_iteration']==1 and h['generated_after_iteration'] is None
                 and h['calendar_year'] is None,'FIXTURE_CONTEXT_MISMATCH')
        _require(_canonical(h['grid']['shape'])==b'[20,20,2]' and h['grid']['nodes_now_generated']==0
                 and type(h['grid']['nodes_now_generated']) is int,'GRID_METADATA_MISMATCH')
        for key,value in {**COUNTER_LIMITS,'worker_processes':1,'wall_seconds_including_import':120,
                          'process_memory_limit_bytes':2147483648}.items():
            _require(type(b[key]) is int and b[key]==value,'BUDGET_MISMATCH')
        rows=p['evidence']['source_files'];modules=h['planned_module_loader']['modules']
        _require(type(rows) is list and type(modules) is list and len(modules)==11
                 and all(type(k) is str for k in modules) and len(set(modules))==11,'MODULE_SET_MISMATCH')
        pins={}
        for row in rows:
            _require(type(row) is dict and set(row)=={'path','bytes','git_blob','sha256'},'INVALID_PIN')
            pin=ModulePin(row['path'],row['bytes'],row['git_blob'],row['sha256'])
            _require(pin.path not in pins,'MODULE_SET_MISMATCH');pins[pin.path]=pin
        _require(set(modules)<=set(pins),'MODULE_SET_MISMATCH')
        fixture={k:h[k] for k in ('context_id','province_order','origin','origin_index','entering_iteration',
                  'generated_after_iteration','calendar_year','scope','state','wage','parameters','grid',
                  'initializer','hjb_controls_proposed_from_annual_source')}
        result=object.__new__(PreexecutionPlanReport)
        values={'plan_pin':expected,'source_head':p['source_head'],'module_pins':tuple(pins[k] for k in modules),
                'fixture_metadata_sha256':hashlib.sha256(_canonical(fixture)).hexdigest(),
                'counter_limits':tuple(COUNTER_LIMITS.items())}
        for name,descriptor in PreexecutionPlanReport.__dataclass_fields__.items():
            object.__setattr__(result,name,values[name] if name in values else descriptor.default)
        return result
    except ExecutionPreflightBlocked:raise
    except (KeyError,TypeError,ValueError,UnicodeError,RecursionError,OverflowError) as error:
        raise ExecutionPreflightBlocked('INVALID_PLAN_JSON') from error

@dataclass(frozen=True)
class CounterSnapshot:
    state:str
    attempted:tuple[tuple[str,int],...]
    admitted:tuple[tuple[str,int],...]
    scope:str='IN_MEMORY_ENGINEERING_COUNTER_NOT_A_DURABLE_SCIENTIFIC_LEDGER'

class AttemptCounter:
    """Check before the guarded body; failures permanently close this instance.

    This in-memory primitive has no reset/restore API and is not a security
    boundary against arbitrary code. The toy supervisor owns a durable intent.
    A future scientific observer must bind its own persistent ledger separately.
    """
    def __init__(self,limits):
        _require(type(limits) is dict and 0<len(limits)<=32,'INVALID_COUNTER_LIMITS')
        _require(all(type(k) is str and re.fullmatch(r'[a-z][a-z0-9_]{0,63}',k)
                     and type(v) is int and 0<=v<=1000000 for k,v in limits.items()),'INVALID_COUNTER_LIMITS')
        self._limits=dict(limits);self._attempted={k:0 for k in limits};self._admitted={k:0 for k in limits}
        self._state='ACTIVE';self._lock=threading.Lock()
    def enter(self,event):
        with self._lock:
            _require(self._state=='ACTIVE','COUNTER_CLOSED')
            if type(event) is not str or event not in self._limits:
                self._state='STOPPED';raise ExecutionPreflightBlocked('UNDECLARED_ENTRY')
            self._attempted[event]+=1
            if self._attempted[event]>self._limits[event]:
                self._state='STOPPED';raise ExecutionPreflightBlocked('ENTRY_LIMIT_EXCEEDED')
            self._admitted[event]+=1
    def finish(self,*,success):
        with self._lock:
            _require(self._state=='ACTIVE','COUNTER_CLOSED')
            _require(type(success) is bool,'INVALID_COMPLETION')
            self._state='COMPLETE' if success else 'STOPPED'
    def snapshot(self):
        with self._lock:
            return CounterSnapshot(self._state,tuple(self._attempted.items()),tuple(self._admitted.items()))
