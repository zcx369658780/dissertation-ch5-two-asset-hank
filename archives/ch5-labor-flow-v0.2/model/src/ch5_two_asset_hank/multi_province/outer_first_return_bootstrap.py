"""Finite decision/claim handoff and prepaid early reads, not run authority.

Only toy capsule bytes are executed in offline tests. Command pins come from
the already checked parent contract; mutual JSON consistency does not prove
Owner identity, Job protection or a qualified cross-process scientific worker.
"""
import base64

DECLARATION_SCHEMA='CH5_FIRST_RETURN_CAPSULE_PYTHON_WORKER_DECLARATION_V1'
CONTEXT_SCHEMA='CH5_FIRST_RETURN_PARENT_BOOTSTRAP_CONTEXT_V1'

# Self-contained standard library source for -I -S -B. Runtime-output reads each
# fit a prepaid 8192-byte reservation; capsule input reads are a separate input.
BOOTSTRAP_SOURCE=r'''import base64,hashlib,json,os,re,stat,sys
from pathlib import Path
def _need(ok,reason):
 if not ok:raise ValueError(reason)
def _sha(raw):return hashlib.sha256(raw).hexdigest()
def _digest(x):return type(x) is str and re.fullmatch('[0-9a-f]{64}',x) is not None
def _pairs(rows):
 d={}
 for k,v in rows:
  _need(k not in d,'DUPLICATE_BOOTSTRAP_KEY');d[k]=v
 return d
def _constant(x):raise ValueError('NONFINITE_BOOTSTRAP_JSON')
def _json(raw):return json.loads(raw,object_pairs_hook=_pairs,parse_constant=_constant)
def _canon(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def _decode(text,limit):
 _need(type(text) is str and len(text)<=4*((limit+2)//3),'BOUNDED_BOOTSTRAP_BASE64_REQUIRED')
 raw=base64.b64decode(text.encode('ascii'),validate=True)
 _need(0<len(raw)<=limit,'BOUNDED_BOOTSTRAP_BYTES_REQUIRED');return raw
def _dirs(root):
 out=[]
 for p in reversed((root,*root.parents)):
  s=p.lstat();attrs=getattr(s,'st_file_attributes',None)
  _need(os.name!='nt' or attrs is not None,'BOOTSTRAP_REPARSE_STATE_UNKNOWN')
  _need(stat.S_ISDIR(s.st_mode) and not stat.S_ISLNK(s.st_mode) and not (attrs or 0)&1024,'BOOTSTRAP_REPARSE_DIRECTORY')
  out.append([s.st_dev,s.st_ino])
 return out
def _read(text,pin,limit,directories=None):
 _need(type(text) is str and 0<len(text)<=4096 and chr(0) not in text and _digest(pin),'EXACT_BOOTSTRAP_PATH_PIN_REQUIRED')
 p=Path(text);_need(p.is_absolute() and '..' not in p.parts,'ABSOLUTE_BOOTSTRAP_PATH_REQUIRED')
 before_dirs=_dirs(p.parent)
 _need(directories is None or before_dirs==directories,'BOOTSTRAP_DIRECTORY_CHANGED')
 s=p.lstat();attrs=getattr(s,'st_file_attributes',0)
 _need(stat.S_ISREG(s.st_mode) and not stat.S_ISLNK(s.st_mode) and not attrs&1024 and 0<s.st_size<=limit,'BOOTSTRAP_FILE_CAP_EXCEEDED')
 with p.open('rb') as f:
  opened=os.fstat(f.fileno())
  _need((s.st_dev,s.st_ino)==(opened.st_dev,opened.st_ino),'BOOTSTRAP_FILE_REPLACED')
  raw=f.read(s.st_size);after=os.fstat(f.fileno())
 now=p.lstat();key=lambda v:(v.st_dev,v.st_ino,v.st_size,v.st_mtime_ns,v.st_ctime_ns)
 _need(key(s)==key(after)==key(now) and len(raw)==s.st_size and _dirs(p.parent)==before_dirs,'BOOTSTRAP_FILE_CHANGED')
 _need(_sha(raw)==pin,'BOOTSTRAP_FILE_PIN_CHANGED');return raw
_need(len(sys.argv)==7,'EXACT_FIRST_RETURN_BOOTSTRAP_ARGS_REQUIRED')
_context_raw=sys.argv[5].encode('utf-8')
_need(0<len(_context_raw)<=16384 and _digest(sys.argv[6]) and _sha(_context_raw)==sys.argv[6],'BOOTSTRAP_CONTEXT_PIN_CHANGED')
_ctx=_json(_context_raw)
_need(type(_ctx) is dict and set(_ctx)=={'schema','contract_raw_b64','decision_raw_b64','allocation_raw_b64','fixed_attempt_sha256','capsule_attempt_sha256','decision_sha256'} and _ctx['schema']=='CH5_FIRST_RETURN_PARENT_BOOTSTRAP_CONTEXT_V1','EXACT_FIRST_RETURN_BOOTSTRAP_CONTEXT_REQUIRED')
_contract_raw=_decode(_ctx['contract_raw_b64'],16384);_decision_raw=_decode(_ctx['decision_raw_b64'],16384);_allocation_raw=_decode(_ctx['allocation_raw_b64'],16384)
_c=_json(_contract_raw);_d=_json(_decision_raw);_a=_json(_allocation_raw)
_need(type(_c) is dict and _c.get('schema')=='CH5_FIRST_RETURN_ATTEMPT_CONTRACT_V1' and _c.get('attempts')==1 and type(_c['attempts']) is int and _c.get('automatic_retry') is False,'EXACT_FIRST_RETURN_BOOTSTRAP_CONTRACT_REQUIRED')
_flags=('producer_invocation_verified','scoped_consumption_permission_active','consumer_ready','runtime_admitted','scientific_acceptance','formal_ha_accepted','FORMAL_SOURCE_FREEZE','Results','model_activation','REAL_GE','live_counts_enforced','complete_byte_accounting')
_need(type(_d) is dict and set(_d)=={'schema','contract_sha256','owner_approved','owner_quote','date','attempts','limits','stop_on_failure','automatic_retry',*_flags} and _d['schema']=='CH5_FIRST_RETURN_A_FINITE_DECISION_V1' and _d['owner_approved'] is True and type(_d['attempts']) is int and _d['attempts']==1 and _d['stop_on_failure'] is True and _d['automatic_retry'] is False and _d['contract_sha256']==_sha(_contract_raw) and _digest(_ctx['decision_sha256']) and _sha(_decision_raw)==_ctx['decision_sha256'] and all(_d[k] is False for k in _flags),'BOOTSTRAP_FINITE_DECISION_CHANGED')
_need(type(_d['owner_quote']) is str and 0<len(_d['owner_quote'])<=4096 and type(_d['date']) is str and re.fullmatch('[0-9]{4}-[0-9]{2}-[0-9]{2}',_d['date']) is not None,'BOOTSTRAP_FINITE_DECISION_METADATA_REQUIRED')
_need(_canon(_d['limits'])==_canon(_c['limits']),'BOOTSTRAP_DECISION_LIMITS_CHANGED')
_finite=('workers','wall_clock_seconds','process_commit_bytes','output_bytes_written','output_bytes_read','output_file_count')
_deferred=('root_solve_entries','residual_evaluations','effective_return_entries','hjb_iterations','sparse_solver_entries','native_subcalls','source_file_bytes_read','array_bytes_copied','serialization_and_digest_bytes')
_limits=_c['limits'];_need(type(_limits) is dict and set(_limits)==set(_finite+_deferred) and all(type(_limits[k]) is int and _limits[k]>0 for k in _finite) and _limits['workers']==1 and all(_limits[k] is None for k in _deferred),'BOOTSTRAP_FINITE_LIMIT_PROFILE_CHANGED')
_need(type(_a) is dict and set(_a)=={'schema','scope_sha256','execution_sha256','output_target_sha256','global_caps','roles','bootstrap_read_reservations'} and _a['schema']=='CH5_FIRST_RETURN_FIXED_OUTPUT_ALLOCATION_V2' and _sha(_allocation_raw)==_c.get('output_allocation_sha256') and _canon(_a['bootstrap_read_reservations'])==_canon({'fixed_attempt':8192,'capsule_attempt':8192}),'BOOTSTRAP_PREPAID_OUTPUT_ALLOCATION_CHANGED')
_need(_a['scope_sha256']==_c['scope_sha256'] and _a['execution_sha256']==_c['counter_identity']['execution_sha256'] and _a['output_target_sha256']==_c['output_target_sha256'] and _canon(_a['global_caps'])==_canon({k:_limits[k] for k in ('output_bytes_written','output_bytes_read','output_file_count')}),'BOOTSTRAP_ALLOCATION_CONTRACT_CHANGED')
_parts={'fixed_attempt':('parent',8192,65536,65536),'capsule_attempt':('parent',8192,32768,32768),'origin':('worker',524288,524288,524288),'worker_log':('worker',65536,65536,0),'supervisor_log':('parent',65536,65536,0)}
_need(type(_a['roles']) is dict and set(_a['roles'])==set(_parts),'BOOTSTRAP_OUTPUT_ROLES_CHANGED')
for _name,(_owner,_w,_rp,_rw) in _parts.items():
 _row=_a['roles'][_name]
 _need(type(_row) is dict and set(_row)=={'path','owner','write_cap','read_caps','parent_directories'} and _row['owner']==_owner and type(_row['write_cap']) is int and _row['write_cap']==_w and _canon(_row['read_caps'])==_canon({'parent':_rp,'worker':_rw}),'BOOTSTRAP_OUTPUT_PARTITION_CHANGED')
_need(sum(v[1] for v in _parts.values())<=_limits['output_bytes_written'] and sum(v[2]+v[3] for v in _parts.values())<=_limits['output_bytes_read'] and len(_parts)<=_limits['output_file_count'],'BOOTSTRAP_OUTPUT_GLOBAL_CAP_CHANGED')
_identity=_c['counter_identity'];_need(type(_identity) is dict and type(_identity.get('origin_index')) is int and _identity['origin_index']==0,'BOOTSTRAP_A_ZERO_IDENTITY_REQUIRED')
_identity_sha=_sha(_canon(_identity))
_cap_raw=_read(sys.argv[1],sys.argv[2],2097152);_cap=_json(_cap_raw)
_need(type(_cap) is dict and set(_cap)=={'schema','source_b64','source_sha256','filename','argv','execution_sha256','source_manifest_sha256','record_sha256'} and _cap['schema']=='CH5_WORKER_BYTE_CAPSULE_V1' and sys.argv[2]==_c['capsule_sha256'],'BOOTSTRAP_CAPSULE_CONTRACT_CHANGED')
_row=_a['roles']['capsule_attempt'];_need(sys.argv[3]==_row['path'] and sys.argv[4]==_ctx['capsule_attempt_sha256'],'BOOTSTRAP_CAPSULE_CLAIM_PATH_CHANGED')
_claim_raw=_read(sys.argv[3],sys.argv[4],8192,_row['parent_directories']);_claim=_json(_claim_raw)
_need(type(_claim) is dict and set(_claim)=={'status','declaration_sha256','capsule_sha256','record_sha256','counter_identity_sha256','runtime_admitted','scientific_acceptance'} and _claim['status']=='ATTEMPT_RESERVED_NOT_RUN_AUTHORITY' and _claim['runtime_admitted'] is False and _claim['scientific_acceptance'] is False and _claim['declaration_sha256']==_c['worker_declaration_sha256'] and _claim['capsule_sha256']==sys.argv[2] and _claim['record_sha256']==_identity['binding_sha256'] and _claim['counter_identity_sha256']==_identity_sha,'BOOTSTRAP_CAPSULE_CLAIM_CHANGED')
_row=_a['roles']['fixed_attempt'];_fixed_path=str(Path(_c['ledger_root'])/_c['reservation_filename'])
_need(_row['path']==_fixed_path and _c['reservation_filename']==_c['scope_sha256']+'.attempt.json','BOOTSTRAP_FIXED_CLAIM_PATH_CHANGED')
_fixed_raw=_read(_fixed_path,_ctx['fixed_attempt_sha256'],8192,_row['parent_directories']);_fixed=_json(_fixed_raw)
_need(type(_fixed) is dict and set(_fixed)=={'schema','status','contract_sha256','decision_sha256','scope_sha256','original_packet_sha256','counter_identity_sha256'} and _fixed['schema']=='CH5_FIRST_RETURN_FIXED_ATTEMPT_RESERVATION_V1' and _fixed['status']=='RESERVED_NOT_RUNTIME_ADMISSION' and _fixed['contract_sha256']==_sha(_contract_raw) and _fixed['decision_sha256']==_ctx['decision_sha256'] and _fixed['scope_sha256']==_c['scope_sha256'] and _fixed['original_packet_sha256']==_c['original_packet_sha256'] and _fixed['counter_identity_sha256']==_identity_sha,'BOOTSTRAP_FIXED_CLAIM_CHANGED')
_need(all(_digest(_cap[k]) for k in ('source_sha256','execution_sha256','source_manifest_sha256','record_sha256')) and _cap['execution_sha256']==_identity['execution_sha256'] and _cap['source_manifest_sha256']==_identity['source_manifest_sha256'] and _cap['record_sha256']==_identity['binding_sha256'],'BOOTSTRAP_CAPSULE_IDENTITY_CHANGED')
_filename=_cap['filename'];_argv=_cap['argv']
_need(type(_filename) is str and len(_filename)<=128 and re.fullmatch('[A-Za-z_][A-Za-z0-9_]*[.]py',_filename) and type(_argv) is list and len(_argv)<=32 and all(type(x) is str and len(x)<=4096 and chr(0) not in x for x in _argv),'BOOTSTRAP_FILENAME_OR_ARGV_CHANGED')
_source=_decode(_cap['source_b64'],1048576);_need(_sha(_source)==_cap['source_sha256'],'BOOTSTRAP_SOURCE_PIN_CHANGED')
_handoff={'schema':'CH5_FIRST_RETURN_VERIFIED_BOOTSTRAP_HANDOFF_V1','parent_context_raw':_context_raw,'contract_raw':_contract_raw,'decision_raw':_decision_raw,'allocation_raw':_allocation_raw,'fixed_attempt_raw':_fixed_raw,'capsule_attempt_raw':_claim_raw,'context_sha256':sys.argv[6],'bootstrap_read_reserved':{'fixed_attempt':8192,'capsule_attempt':8192},'bootstrap_read_returned':{'fixed_attempt':len(_fixed_raw),'capsule_attempt':len(_claim_raw)},'parent_authenticated':False,'runtime_admitted':False,'scientific_acceptance':False}
sys.argv=[_filename,*_argv]
_namespace={'__name__':'__main__','__file__':_filename,'__package__':None,'__spec__':None,'CH5_FIRST_RETURN_BOOTSTRAP_CONTEXT':_handoff}
exec(compile(_source,_filename,'exec',dont_inherit=True,optimize=0),_namespace)
'''


def prepare_first_return_bootstrap_context(contract,*,capsule_attempt_sha256):
    from . import outer_first_return_attempt_contract as attempts
    from . import outer_first_return_output_budget as budgets
    attempts._require(type(contract) is attempts.FirstReturnAttemptContract,'EXACT_FIRST_RETURN_BOOTSTRAP_CONTRACT_REQUIRED')
    a=contract._state
    attempts.require_first_return_saved_inputs_consumed(contract,contract.counter,contract.identity,a['worker_declaration_raw'])
    d=attempts._json(contract.contract_json)
    attempts._require(a['output_allocation_raw'] is not None and 'output_allocation_sha256' in d,
        'PREPAID_BOOTSTRAP_ALLOCATION_REQUIRED')
    allocation=budgets._decode(a['output_allocation_raw'],d['output_allocation_sha256'])
    attempts._require(allocation['schema']==budgets.BOOTSTRAP_SCHEMA,'PREPAID_BOOTSTRAP_ALLOCATION_REQUIRED')
    attempts._decision(contract,a['decision_raw'],a['decision_sha256'])
    attempts._require(attempts.policy._digest(capsule_attempt_sha256),'EXACT_BOOTSTRAP_CAPSULE_ATTEMPT_PIN_REQUIRED')
    encode=lambda raw:base64.b64encode(raw).decode('ascii')
    raw=attempts._canonical(dict(schema=CONTEXT_SCHEMA,contract_raw_b64=encode(contract.contract_json),
        decision_raw_b64=encode(a['decision_raw']),allocation_raw_b64=encode(a['output_allocation_raw']),
        fixed_attempt_sha256=a['reservation_sha256'],capsule_attempt_sha256=capsule_attempt_sha256,
        decision_sha256=a['decision_sha256']))
    attempts._require(len(raw)<=16384,'BOUNDED_PARENT_BOOTSTRAP_CONTEXT_REQUIRED')
    return raw


def _adopt_first_return_bootstrap_handoff(contract,handoff,worker_budget,*,expected_context_sha256):
    """Bind decoded metadata to a new worker-local contract; no fresh reservation.

    The caller must get the context pin from the checked bootstrap transport.
    This is a private protocol seam, not parent/Owner authentication or an OS
    admission API. Actual scientific/public execution remains unavailable.
    """
    from . import outer_first_return_attempt_contract as attempts
    from . import outer_first_return_output_budget as budgets
    need=attempts._require;sha=attempts._sha
    need(type(contract) is attempts.FirstReturnAttemptContract and contract._state['status']=='PREPARED'
        and contract._state['output_budget'] is None and contract._state['worker_output_budget'] is None,
        'UNUSED_WORKER_LOCAL_BOOTSTRAP_CONTRACT_REQUIRED')
    need(type(worker_budget) is budgets.FirstReturnOutputBudget and worker_budget.actor=='worker'
        and worker_budget._state.get('bootstrap_contract_owner') is None,'UNUSED_WORKER_BOOTSTRAP_BUDGET_REQUIRED')
    contract.check();allocation=worker_budget.check();a=contract._state
    need(allocation['schema']==budgets.BOOTSTRAP_SCHEMA and worker_budget.allocation_raw==a['output_allocation_raw'],
        'WORKER_BOOTSTRAP_ALLOCATION_CHANGED')
    keys={'schema','parent_context_raw','contract_raw','decision_raw','allocation_raw','fixed_attempt_raw',
        'capsule_attempt_raw','context_sha256','bootstrap_read_reserved','bootstrap_read_returned',
        'parent_authenticated','runtime_admitted','scientific_acceptance'}
    need(type(handoff) is dict and set(handoff)==keys
        and handoff['schema']=='CH5_FIRST_RETURN_VERIFIED_BOOTSTRAP_HANDOFF_V1'
        and all(handoff[k] is False for k in ('parent_authenticated','runtime_admitted','scientific_acceptance')),
        'EXACT_UNQUALIFIED_BOOTSTRAP_HANDOFF_REQUIRED')
    raw=handoff['parent_context_raw']
    need(type(raw) is bytes and 0<len(raw)<=16384 and attempts.policy._digest(expected_context_sha256)
        and sha(raw)==handoff['context_sha256']==expected_context_sha256,'WORKER_BOOTSTRAP_CONTEXT_PIN_CHANGED')
    ctx=attempts._json(raw)
    need(type(ctx) is dict and set(ctx)=={'schema','contract_raw_b64','decision_raw_b64','allocation_raw_b64',
        'fixed_attempt_sha256','capsule_attempt_sha256','decision_sha256'} and ctx['schema']==CONTEXT_SCHEMA,
        'EXACT_FIRST_RETURN_BOOTSTRAP_CONTEXT_REQUIRED')
    for name in ('contract','decision','allocation'):
        value=handoff[name+'_raw']
        need(type(value) is bytes and len(value)<=16384
            and base64.b64decode(ctx[name+'_raw_b64'],validate=True)==value,'WORKER_BOOTSTRAP_RETAINED_BYTES_CHANGED')
    need(handoff['contract_raw']==contract.contract_json and handoff['allocation_raw']==a['output_allocation_raw'],
        'WORKER_BOOTSTRAP_ORIGINAL_CONTRACT_CHANGED')
    attempts._decision(contract,handoff['decision_raw'],ctx['decision_sha256'])
    need(attempts._canonical(handoff['bootstrap_read_reserved'])==attempts._canonical(budgets.BOOTSTRAP_READ_RESERVATIONS),
        'WORKER_BOOTSTRAP_READ_RESERVATIONS_CHANGED')
    need(type(handoff['bootstrap_read_returned']) is dict
        and set(handoff['bootstrap_read_returned'])==set(budgets.BOOTSTRAP_READ_RESERVATIONS),
        'WORKER_BOOTSTRAP_READ_OBSERVATIONS_REQUIRED')
    for name in ('fixed_attempt','capsule_attempt'):
        value=handoff[name+'_raw'];n=handoff['bootstrap_read_returned'].get(name)
        need(type(value) is bytes and 0<len(value)<=8192 and type(n) is int and n==len(value)
            and sha(value)==ctx[name+'_sha256'],'WORKER_BOOTSTRAP_CLAIM_BYTES_CHANGED')
    worker_budget._state['bootstrap_contract_owner']=contract
    try:
        for name in ('fixed_attempt','capsule_attempt'):
            need(worker_budget.read(name,limit=8192)==handoff[name+'_raw'],'WORKER_BOOTSTRAP_CLAIM_READBACK_CHANGED')
        a.update(status='SAVED_INPUTS_CONSUMED_NOT_RUNTIME_ADMISSION',worker_output_budget=worker_budget,
            decision_raw=handoff['decision_raw'],decision_sha256=ctx['decision_sha256'],
            reservation_raw=handoff['fixed_attempt_raw'],reservation_sha256=ctx['fixed_attempt_sha256'],
            bootstrap_handoff_sha256=expected_context_sha256)
        contract.check()
    except BaseException as error:
        a.update(status='STOPPED',failure=type(error).__name__+':'+str(error));raise
    return contract.snapshot()
