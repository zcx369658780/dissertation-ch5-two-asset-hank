"""Fixed output partitions for one A return; no budget or runtime authority.

Disjoint writer roles and reader sublimits sum to the explicit proposed global
caps, without cross-process mutable counters. Only routed I/O is covered here;
unrouted/native writes and live OS enforcement remain separate obligations.
"""
from dataclasses import dataclass, field
from contextlib import contextmanager, redirect_stdout, redirect_stderr
import os
from pathlib import Path
import re

from . import outer_first_return_policy as policy
from . import outer_origin_output_binding as outputs

_require=policy._require
_sha=policy._sha
_canonical=policy.executor._canonical
_json=policy.executor.decode_saved_json
SCHEMA='CH5_FIRST_RETURN_FIXED_OUTPUT_ALLOCATION_V1'
BOOTSTRAP_SCHEMA='CH5_FIRST_RETURN_FIXED_OUTPUT_ALLOCATION_V2'
BOOTSTRAP_READ_RESERVATIONS={'fixed_attempt':8192,'capsule_attempt':8192}
# owner, write capacity, parent-read capacity, worker-read capacity
PARTITIONS={'fixed_attempt':('parent',8192,65536,65536),
    'capsule_attempt':('parent',8192,32768,32768),
    'origin':('worker',524288,524288,524288),
    'worker_log':('worker',65536,65536,0),
    'supervisor_log':('parent',65536,65536,0)}
_OWNERS={}


def _path(text):
    _require(type(text) is str and 0<len(text)<=4096 and '\0' not in text,'EXPLICIT_OUTPUT_PATH_REQUIRED')
    p=Path(text)
    _require(p.is_absolute() and str(p)==os.path.abspath(p) and '..' not in p.parts
        and all(not any(c in part for c in ':<>"|?*') and part[-1] not in '. ' for part in p.parts[1:])
        and p.name.split('.')[0].upper() not in {'CON','PRN','AUX','NUL',
            *(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))},'CANONICAL_OUTPUT_PATH_REQUIRED')
    return p


def _decode(raw,pin):
    _require(type(raw) is bytes and 0<len(raw)<=32768 and policy._digest(pin) and _sha(raw)==pin,
        'OUTPUT_ALLOCATION_EXTERNAL_PIN_CHANGED')
    d=_json(raw)
    _require(type(d) is dict,'EXACT_FIRST_RETURN_OUTPUT_ALLOCATION_REQUIRED')
    early=d.get('schema')==BOOTSTRAP_SCHEMA
    _require(set(d)=={'schema','scope_sha256','execution_sha256','output_target_sha256',
        'global_caps','roles',*(['bootstrap_read_reservations'] if early else [])}
        and d['schema'] in (SCHEMA,BOOTSTRAP_SCHEMA)
        and all(policy._digest(d[k]) for k in ('scope_sha256','execution_sha256','output_target_sha256')),
        'EXACT_FIRST_RETURN_OUTPUT_ALLOCATION_REQUIRED')
    if early:
        _require(type(d['bootstrap_read_reservations']) is dict
            and _canonical(d['bootstrap_read_reservations'])==_canonical(BOOTSTRAP_READ_RESERVATIONS),
            'EXACT_BOOTSTRAP_READ_RESERVATIONS_REQUIRED')
    caps=d['global_caps']
    _require(type(caps) is dict and set(caps)=={'output_bytes_written','output_bytes_read','output_file_count'}
        and all(type(v) is int and v>0 for v in caps.values()),'EXPLICIT_OUTPUT_GLOBAL_CAPS_REQUIRED')
    _require(type(d['roles']) is dict and set(d['roles'])==set(PARTITIONS),'EXACT_FIVE_OUTPUT_ROLES_REQUIRED')
    paths=set();written=read=0
    for name,(owner,w,rp,rw) in PARTITIONS.items():
        row=d['roles'][name]
        _require(type(row) is dict and set(row)=={'path','owner','write_cap','read_caps','parent_directories'}
            and row['owner']==owner and type(row['write_cap']) is int and row['write_cap']==w
            and type(row['read_caps']) is dict and set(row['read_caps'])=={'parent','worker'}
            and all(type(row['read_caps'][k]) is int for k in ('parent','worker'))
            and row['read_caps']==dict(parent=rp,worker=rw),'FIXED_OUTPUT_ROLE_PARTITION_CHANGED')
        path=_path(row['path']);key=str(path).casefold()
        _require(key not in paths,'OUTPUT_ROLE_PATH_COLLISION');paths.add(key)
        _require(_canonical(outputs._directory_identity(path.parent))==_canonical(row['parent_directories']),
            'OUTPUT_ALLOCATION_DIRECTORY_CHANGED')
        written+=w;read+=rp+rw
    _require(written<=caps['output_bytes_written'] and read<=caps['output_bytes_read']
        and len(PARTITIONS)<=caps['output_file_count'],'OUTPUT_PARTITIONS_EXCEED_GLOBAL_CAPS')
    return d


def prepare_first_return_output_allocation(plan,*,original_packet_sha256,ledger_root,worker_root,output_target,limits,bootstrap_metered=False):
    outputs._check_target(output_target)
    _require(output_target.plan is plan and policy._digest(original_packet_sha256),'ORIGINAL_OUTPUT_ALLOCATION_PLAN_REQUIRED')
    scope=_sha(_canonical(dict(project='dissertation-ch5-two-asset-hank',origin_index=0,
        entering_iteration=2,original_packet_sha256=original_packet_sha256)))
    paths=dict(fixed_attempt=Path(ledger_root)/(scope+'.attempt.json'),
        capsule_attempt=Path(worker_root)/(plan.binding.binding_sha256+'.attempt.json'),
        origin=output_target.output_root/output_target.artifact_name,
        worker_log=output_target.output_root/'worker_log.jsonl',supervisor_log=output_target.output_root/'supervisor_log.jsonl')
    roles={name:dict(path=str(p),owner=PARTITIONS[name][0],write_cap=PARTITIONS[name][1],
        read_caps=dict(parent=PARTITIONS[name][2],worker=PARTITIONS[name][3]),
        parent_directories=outputs._directory_identity(p.parent)) for name,p in paths.items()}
    _require(type(bootstrap_metered) is bool,'EXPLICIT_BOOTSTRAP_ALLOCATION_MODE_REQUIRED')
    body=dict(schema=BOOTSTRAP_SCHEMA if bootstrap_metered else SCHEMA,scope_sha256=scope,execution_sha256=plan.execution_sha256,
        output_target_sha256=_sha(output_target.identity_json),roles=roles,
        global_caps={k:limits[k] for k in ('output_bytes_written','output_bytes_read','output_file_count')})
    if bootstrap_metered:body['bootstrap_read_reservations']=dict(BOOTSTRAP_READ_RESERVATIONS)
    raw=_canonical(body)
    _decode(raw,_sha(raw));return raw


@dataclass(frozen=True,init=False)
class FirstReturnOutputBudget:
    allocation_raw: bytes
    actor: str
    _state: dict=field(repr=False)

    def __init__(self,*args,**kwargs):raise ValueError('FIRST_RETURN_OUTPUT_BUDGET_FACTORY_REQUIRED')

    def check(self):
        a=self._state
        _require(a['status']=='OPEN' and self.actor==a['actor'] and self.allocation_raw==a['raw']
            and _OWNERS.get((a['pin'],self.actor)) is self,'OUTPUT_BUDGET_STATE_OR_OWNER_CHANGED')
        decoded=_decode(self.allocation_raw,a['pin'])
        if a.get('output_channel_reference') is not None or a.get('output_channel') is not None:
            channel=a['output_channel']
            _require(channel is not None and channel is a['output_channel_reference'] and channel.record_raw==a['output_channel_record']
                and all(all(x is y for x,y in zip(_method_key(getattr(channel,name)),key))
                    for name,key in a['output_channel_keys'].items()),'OUTPUT_CHANNEL_BINDING_CHANGED')
            channel._check()
        return decoded

    def _stop(self,error):
        if self._state['status']=='OPEN':self._state.update(status='STOPPED',failure=type(error).__name__+':'+str(error))

    def _row(self,name,write=False):
        d=self.check();_require(type(name) is str and name in PARTITIONS,'EXACT_OUTPUT_ROLE_REQUIRED')
        row=d['roles'][name]
        _require(not write or row['owner']==self.actor,'OUTPUT_WRITER_ROLE_CHANGED')
        return row,Path(row['path']),self._state['charges'][name]

    def write(self,name,raw,*,append=False):
        """Reserve before exclusive create/append; failures and partial bytes stay consumed."""
        try:
            row,path,c=self._row(name,True)
            _require(type(raw) is bytes and len(raw)>0 and type(append) is bool,'EXACT_NONEMPTY_OUTPUT_BYTES_REQUIRED')
            _require(not append or name in ('worker_log','supervisor_log'),'APPEND_ONLY_FOR_FIXED_LOG_ROLES')
            _require(c['write_reserved']+len(raw)<=row['write_cap'],'OUTPUT_WRITE_PARTITION_EXCEEDED')
            _require(c['creates']==0 or append,'OUTPUT_ROLE_ALREADY_CREATED')
            if c['creates']:
                s=outputs._regular_path(path)
                _require((s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)==c['file_stamp'],'OUTPUT_APPEND_FILE_CHANGED')
            create=c['creates']==0;c['write_reserved']+=len(raw)
            if create:c['creates']=1
            channel=self._state.get('output_channel')
            if channel is not None:
                _require(channel.write(name,raw,append=append)==_sha(raw),'BROKER_OUTPUT_WRITE_ACK_CHANGED')
                s=outputs._regular_path(path)
                _require(s.st_size==c['write_reserved'],'BROKER_OUTPUT_FILE_SIZE_CHANGED')
                c['write_returned']+=len(raw)
                c['file_stamp']=(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
            else:
                with path.open('xb' if create else 'ab') as f:
                    self.check();n=f.write(raw)
                    if type(n) is int and n>0:c['write_returned']+=n
                    _require(n==len(raw),'OUTPUT_PARTIAL_WRITE_RETAINED')
                    f.flush();os.fsync(f.fileno());s=os.fstat(f.fileno())
                    c['file_stamp']=(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
            self.check();return _sha(raw)
        except BaseException as error:self._stop(error);raise

    def read(self,name,*,limit=None):
        """Reserve the observed size before bounded read; no read_bytes/unbounded read."""
        try:
            row,path,c=self._row(name);s=outputs._regular_path(path)
            _require(limit is None or type(limit) is int and limit>=0,'EXACT_OPTIONAL_OUTPUT_READ_LIMIT_REQUIRED')
            cap=row['read_caps'][self.actor]
            _require(cap>0 and s.st_size<=cap-c['read_reserved']
                and (limit is None or s.st_size<=limit),'OUTPUT_READ_PARTITION_EXCEEDED')
            c['read_reserved']+=s.st_size
            channel=self._state.get('output_channel')
            if channel is not None:
                raw=channel.read(name,limit=s.st_size)
                _require(type(raw) is bytes,'EXACT_BROKER_OUTPUT_READ_BYTES_REQUIRED')
                after=outputs._regular_path(path)
            else:
                with path.open('rb') as f:
                    opened=os.fstat(f.fileno())
                    _require((s.st_dev,s.st_ino)==(opened.st_dev,opened.st_ino),'OUTPUT_READ_FILE_CHANGED')
                    raw=f.read(s.st_size);after=os.fstat(f.fileno())
            self.check();now=outputs._regular_path(path)
            key=lambda v:(v.st_dev,v.st_ino,v.st_size,v.st_mtime_ns,v.st_ctime_ns)
            _require(len(raw)==s.st_size and key(s)==key(after)==key(now),'OUTPUT_READ_FILE_CHANGED')
            c['read_returned']+=len(raw);return raw
        except BaseException as error:self._stop(error);raise

    def event(self,name,value):return self.write(name,_canonical(value)+b'\n',append=True)

    def snapshot(self):
        early=self._state['bootstrap_read_reservations']
        return _canonical(dict(scope='ROUTED_FIRST_RETURN_OUTPUT_PARTITIONS_NOT_RUNTIME_ADMISSION',actor=self.actor,
            allocation_sha256=self._state['pin'],status=self._state['status'],failure=self._state['failure'],
            charges=self._state['charges'],reserved_capacity_is_not_actual_IO=True,
            all_native_or_unrouted_writes_covered=False,
            **({} if not early else dict(bootstrap_read_reservations=early,
                bootstrap_read_observations_are_separate=True)),
            **({} if self._state.get('output_channel') is None else dict(
                routed_output_via_broker=True,broker_quota_is_mirror_not_extra_capacity=True,
                output_channel=self._state['output_channel'].snapshot())),
            **dict.fromkeys(policy.FALSE_FLAGS,False)))


def _method_key(method):
    function=getattr(method,'__func__',method)
    return getattr(method,'__self__',None),function,getattr(function,'__code__',None)


def _bind_worker_output_channel(budget,channel):
    """Private pre-handoff route binding. Does not install an OS sandbox or trust."""
    _require(type(budget) is FirstReturnOutputBudget and budget.actor=='worker'
        and budget._state.get('output_channel') is None and budget._state.get('output_channel_server') is None
        and budget._state.get('bootstrap_contract_owner') is None
        and all(c['creates']==c['write_reserved']==c['read_returned']==0 for c in budget._state['charges'].values()),
        'UNUSED_WORKER_OUTPUT_CHANNEL_BINDING_REQUIRED')
    allocation=budget.check();record=_json(channel.record_raw)
    _require(record.get('output_allocation_sha256')==budget._state['pin']
        and record.get('scope_sha256')==allocation['scope_sha256']
        and record.get('counter_identity',{}).get('execution_sha256')==allocation['execution_sha256'],
        'OUTPUT_CHANNEL_SAME_RECORD_REQUIRED')
    methods={name:getattr(channel,name,None) for name in ('_check','write','read','snapshot')}
    _require(all(callable(method) for method in methods.values()),'COMPLETE_WORKER_OUTPUT_CHANNEL_REQUIRED')
    channel._check()
    budget._state.update(output_channel=channel,output_channel_reference=channel,
        output_channel_record=channel.record_raw,output_channel_keys={name:_method_key(method) for name,method in methods.items()})
    budget.check()


def prepare_first_return_output_budget(raw,*,expected_sha256,actor):
    d=_decode(raw,expected_sha256);_require(type(actor) is str and actor in ('parent','worker'),'EXACT_OUTPUT_ACTOR_REQUIRED')
    key=(expected_sha256,actor);_require(key not in _OWNERS,'OUTPUT_ACTOR_ALREADY_PREPARED_NO_RESET')
    result=object.__new__(FirstReturnOutputBudget)
    state=dict(raw=raw,pin=expected_sha256,actor=actor,status='OPEN',failure=None,
        bootstrap_read_reservations=dict(d.get('bootstrap_read_reservations',{})) if actor=='worker' else {},
        charges={k:dict(creates=0,write_reserved=0,write_returned=0,read_reserved=0,read_returned=0,file_stamp=None) for k in PARTITIONS})
    for name,charge in state['bootstrap_read_reservations'].items():state['charges'][name]['read_reserved']=charge
    for k,v in dict(allocation_raw=raw,actor=actor,_state=state).items():object.__setattr__(result,k,v)
    _OWNERS[key]=result;result.check();return result


def require_origin_output_budget(budget,target,*,actor=None):
    _require(type(budget) is FirstReturnOutputBudget and (actor is None or budget.actor==actor),
        'EXACT_ORIGIN_OUTPUT_BUDGET_REQUIRED')
    d=budget.check()
    _require(d['execution_sha256']==target.plan.execution_sha256
        and d['output_target_sha256']==_sha(target.identity_json)
        and d['roles']['origin']['path']==str(target.output_root/target.artifact_name),
        'ORIGIN_OUTPUT_BUDGET_TARGET_CHANGED')


class _WorkerTextStream:
    encoding='utf-8'
    def __init__(self,budget,channel):self.budget=budget;self.channel=channel
    def write(self,text):
        try:
            row,_path,c=self.budget._row('worker_log',True)
            _require(type(text) is str and len(text)<=row['write_cap']-c['write_reserved'],
                'WORKER_TEXT_CAPACITY_EXCEEDED')
            if text:self.budget.event('worker_log',dict(channel=self.channel,text=text))
            return len(text)
        except BaseException as error:self.budget._stop(error);raise
    def flush(self):pass
    def isatty(self):return False
    def fileno(self):raise OSError('WORKER_NATIVE_STANDARD_HANDLE_NOT_EXPOSED')


@contextmanager
def capture_first_return_worker_streams(budget):
    _require(type(budget) is FirstReturnOutputBudget and budget.actor=='worker','EXACT_WORKER_STREAM_BUDGET_REQUIRED')
    budget.check()
    with redirect_stdout(_WorkerTextStream(budget,'stdout')),redirect_stderr(_WorkerTextStream(budget,'stderr')):
        yield
