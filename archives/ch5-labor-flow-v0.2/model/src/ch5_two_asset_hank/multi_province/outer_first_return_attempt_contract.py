"""Pinned first-return decision, ledger reservation and saved-input consumption.

An external decision digest is an orchestration trust input, not authenticated
by this parser. No actual Owner decision is supplied by this module. Reserving
or consuming saved inputs neither starts a worker nor grants scientific
acceptance. Public scientific execution remains closed.
"""
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import stat

from . import outer_first_return_policy as policy
from . import outer_origin_output_binding as outputs
from . import outer_worker_capsule as capsules

_require=policy._require
_sha=policy._sha
_canonical=policy.executor._canonical
_json=policy.executor.decode_saved_json
ANCHOR_NAME='first_return_ledger_anchor.json'
FLAGS=policy.FALSE_FLAGS
DECISION_FIELDS={'schema','contract_sha256','owner_approved','owner_quote','date',
    'attempts','limits','stop_on_failure','automatic_retry',*FLAGS}


def _bounded_regular_read(path,limit):
    before=path.lstat()
    _require(stat.S_ISREG(before.st_mode) and not stat.S_ISLNK(before.st_mode)
        and not getattr(before,'st_file_attributes',0)&1024 and 0<before.st_size<=limit,
        'BOUNDED_REGULAR_LEDGER_FILE_REQUIRED')
    with path.open('rb') as f:
        opened=os.fstat(f.fileno())
        _require((opened.st_dev,opened.st_ino)==(before.st_dev,before.st_ino),'LEDGER_FILE_REPLACED')
        raw=f.read(limit+1)
    after=path.lstat()
    key=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
    _require(key(before)==key(after) and len(raw)==before.st_size,'LEDGER_FILE_REPLACED')
    return raw


def _ledger(root,expected_anchor_sha256,scope_sha256):
    _require(isinstance(root,Path),'EXPLICIT_LEDGER_PATH_REQUIRED')
    _require(root.is_absolute() and '..' not in root.parts,'EXACT_ABSOLUTE_LEDGER_ROOT_REQUIRED')
    directories=outputs._directory_identity(root)
    raw=_bounded_regular_read(root/ANCHOR_NAME,16384)
    _require(policy._digest(expected_anchor_sha256) and _sha(raw)==expected_anchor_sha256,'LEDGER_ANCHOR_PIN_CHANGED')
    d=_json(raw)
    _require(type(d) is dict and set(d)=={'schema','project','scope_sha256','ledger_instance_id'}
        and d['schema']=='CH5_FIRST_RETURN_FIXED_LEDGER_ANCHOR_V1'
        and d['project']=='dissertation-ch5-two-asset-hank' and d['scope_sha256']==scope_sha256
        and type(d['ledger_instance_id']) is str and re.fullmatch('[0-9a-f]{32}',d['ledger_instance_id']),
        'EXACT_FIRST_RETURN_LEDGER_ANCHOR_REQUIRED')
    return directories


@dataclass(frozen=True,init=False)
class FirstReturnAttemptContract:
    plan: object
    counter: object
    identity: object
    output_target: object
    ledger_root: Path
    contract_json: bytes
    _state: dict=field(repr=False)

    def __init__(self,*args,**kwargs):raise ValueError('FIRST_RETURN_ATTEMPT_CONTRACT_FACTORY_REQUIRED')

    def check(self):
        a=self._state
        _require(all(x is y for x,y in zip((self.plan,self.counter,self.identity,self.output_target,self.ledger_root),a['references'])),
            'FIRST_RETURN_ATTEMPT_OBJECT_CHANGED')
        _require(self.contract_json==a['contract_json'],'FIRST_RETURN_ATTEMPT_CONTRACT_CHANGED')
        d=_json(self.contract_json)
        _require(type(a['worker_declaration_raw']) is bytes
            and _sha(a['worker_declaration_raw'])==d['worker_declaration_sha256'],'FIRST_RETURN_WORKER_DECLARATION_PIN_CHANGED')
        outputs._check_target(self.output_target)
        _require(self.output_target.plan is self.plan and self.counter._identity is self.identity
            and policy.counters._identity_bytes(self.identity)==a['identity_json']
            and self.counter._seed==a['counter_seed'] and self.counter._status=='OPEN'
            and _canonical(dict(self.counter._limits))==_canonical(a['limits'])
            and type(self.counter._event_limit) is int and self.counter._event_limit==d['event_limit']
            and self.counter._first_return_profile==dict(
                scope='FIRST_RETURN_A_DECLARED_PARTIAL_LIMITS_NOT_RUN_AUTHORITY',
                policy_binding_sha256=d['policy_binding_sha256']),
            'FIRST_RETURN_ATTEMPT_PLAN_COUNTER_CHANGED')
        bound=policy.prepare_first_return_policy_binding(self.plan,policy_raw=a['policy_raw'],
            expected_policy_sha256=d['policy_sha256'],original_packet=a['original_packet'])
        _require(_sha(_canonical(bound))==d['policy_binding_sha256'],'FIRST_RETURN_ATTEMPT_POLICY_CHANGED')
        _require(_ledger(self.ledger_root,d['ledger_anchor_sha256'],d['scope_sha256'])==a['directories'],
            'FIRST_RETURN_LEDGER_DIRECTORY_CHANGED')
        if a['output_allocation_raw'] is not None:
            from .outer_first_return_output_budget import _decode
            _decode(a['output_allocation_raw'],d['output_allocation_sha256'])
            if a['output_budget'] is not None:a['output_budget'].check()
            if a['worker_output_budget'] is not None:
                a['worker_output_budget'].check()
                _require(a['worker_output_budget']._state.get('bootstrap_contract_owner') is self,
                    'FIRST_RETURN_WORKER_BOOTSTRAP_OWNER_CHANGED')

    def snapshot(self):
        a=self._state
        return _canonical(dict(scope='SCOPED_FIRST_RETURN_ATTEMPT_CONTRACT_NOT_RUNTIME_ADMISSION',
            contract_sha256=_sha(self.contract_json),status=a['status'],failure=a['failure'],
            reservation_sha256=a['reservation_sha256'],decision_sha256=a['decision_sha256'],
            external_decision_pin_is_not_parser_authentication=True,
            fixed_directory_identity_checked_at_preparation=True,actual_trusted_global_ledger_verified=False,
            scientific_dispatch_implemented=False,
            **({} if a['bootstrap_handoff_sha256'] is None else dict(
                bootstrap_handoff_sha256=a['bootstrap_handoff_sha256'],worker_handoff_is_not_process_authentication=True)),
            **dict.fromkeys(FLAGS,False)))


def prepare_first_return_attempt_contract(plan,identity,*,policy_raw,expected_policy_sha256,original_packet,
        limits,event_limit,cleanup_wait_ms,ledger_root,expected_ledger_anchor_sha256,
        worker_declaration_raw,capsule_raw,output_target,output_allocation_raw=None,expected_output_allocation_sha256=None):
    """Bind exact proposed identities without writing, consuming or approving anything."""
    bound=policy.prepare_first_return_policy_binding(plan,policy_raw=policy_raw,
        expected_policy_sha256=expected_policy_sha256,original_packet=original_packet)
    counter=policy.prepare_first_return_counter_replay(plan,identity,limits,event_limit=event_limit,
        policy_raw=policy_raw,expected_policy_sha256=expected_policy_sha256,original_packet=original_packet)
    _require(type(cleanup_wait_ms) is int and 0<cleanup_wait_ms<0xFFFFFFFF,'EXPLICIT_FINITE_CLEANUP_WAIT_REQUIRED')
    _require(type(output_target) is outputs.OriginOutputTarget and output_target.plan is plan,
        'FIRST_RETURN_ORIGINAL_OUTPUT_TARGET_REQUIRED')
    outputs._check_target(output_target)
    _require(_sha(output_target.identity_json)==identity.output_target_sha256,'FIRST_RETURN_OUTPUT_PIN_CHANGED')
    _require(type(worker_declaration_raw) is bytes and 0<len(worker_declaration_raw)<=1024*1024
        and _sha(worker_declaration_raw)==identity.worker_claim_sha256,'FIRST_RETURN_WORKER_DECLARATION_PIN_CHANGED')
    capsule=capsules.decode_worker_capsule(capsule_raw,_sha(capsule_raw))
    capsules.check_context(capsule,identity)
    declaration=_json(worker_declaration_raw)
    bootstrap_source=capsules.BOOTSTRAP_SOURCE
    if type(declaration) is dict and declaration.get('schema')=='CH5_FIRST_RETURN_CAPSULE_PYTHON_WORKER_DECLARATION_V1':
        from .outer_first_return_bootstrap import BOOTSTRAP_SOURCE
        bootstrap_source=BOOTSTRAP_SOURCE
    _require(type(declaration) is dict and declaration.get('schema') in
        ('CH5_CAPSULE_PYTHON_WORKER_DECLARATION_V1','CH5_FIRST_RETURN_CAPSULE_PYTHON_WORKER_DECLARATION_V1')
        and declaration.get('capsule_sha256')==_sha(capsule_raw)
        and declaration.get('worker_sha256')==_sha(capsule.source)
        and declaration.get('bootstrap_sha256')==_sha(bootstrap_source.encode()),
        'FIRST_RETURN_CAPSULE_DECLARATION_BINDING_REQUIRED')
    scope_sha256=_sha(_canonical(dict(project='dissertation-ch5-two-asset-hank',origin_index=0,
        entering_iteration=2,original_packet_sha256=_sha(original_packet))))
    directories=_ledger(ledger_root,expected_ledger_anchor_sha256,scope_sha256)
    identity_json=policy.counters._identity_bytes(identity)
    body=dict(schema='CH5_FIRST_RETURN_ATTEMPT_CONTRACT_V1',policy_sha256=expected_policy_sha256,
        policy_binding_sha256=_sha(_canonical(bound)),scope_sha256=scope_sha256,
        original_packet_sha256=_sha(original_packet),counter_identity=_json(identity_json),
        limits=dict(limits),event_limit=event_limit,cleanup_wait_ms=cleanup_wait_ms,
        worker_declaration_sha256=_sha(worker_declaration_raw),capsule_sha256=_sha(capsule_raw),
        output_target_sha256=identity.output_target_sha256,ledger_root=str(ledger_root),
        ledger_directory_identities=directories,ledger_anchor_sha256=expected_ledger_anchor_sha256,
        reservation_filename=scope_sha256+'.attempt.json',attempts=1,automatic_retry=False,
        declaration_paths_and_environment_not_yet_native_validated=True)
    _require((output_allocation_raw is None)==(expected_output_allocation_sha256 is None),
        'OUTPUT_ALLOCATION_AND_EXTERNAL_PIN_REQUIRED_TOGETHER')
    if output_allocation_raw is not None:
        from .outer_first_return_output_budget import _decode
        allocation=_decode(output_allocation_raw,expected_output_allocation_sha256)
        _require(allocation['scope_sha256']==scope_sha256 and allocation['execution_sha256']==plan.execution_sha256
            and allocation['output_target_sha256']==identity.output_target_sha256
            and allocation['global_caps']=={k:limits[k] for k in allocation['global_caps']}
            and allocation['roles']['origin']['path']==str(output_target.output_root/output_target.artifact_name)
            and allocation['roles']['fixed_attempt']['path']==str(ledger_root/(scope_sha256+'.attempt.json'))
            and allocation['roles']['capsule_attempt']['path']==declaration.get('attempt_path'),
            'FIRST_RETURN_OUTPUT_ALLOCATION_BINDING_CHANGED')
        body['output_allocation_sha256']=expected_output_allocation_sha256
    if declaration['schema']=='CH5_FIRST_RETURN_CAPSULE_PYTHON_WORKER_DECLARATION_V1':
        _require(output_allocation_raw is not None and allocation['schema']=='CH5_FIRST_RETURN_FIXED_OUTPUT_ALLOCATION_V2',
            'PREPAID_BOOTSTRAP_ALLOCATION_REQUIRED')
    raw=_canonical(body)
    result=object.__new__(FirstReturnAttemptContract)
    refs=(plan,counter,identity,output_target,ledger_root)
    state=dict(references=refs,contract_json=raw,identity_json=identity_json,counter_seed=counter._seed,
        limits=dict(limits),directories=directories,policy_raw=policy_raw,original_packet=original_packet,
        status='PREPARED',failure=None,decision_sha256=None,decision_raw=None,reservation_sha256=None,reservation_raw=None,
        output_allocation_raw=output_allocation_raw,output_budget=None,worker_output_budget=None,
        bootstrap_handoff_sha256=None,worker_declaration_raw=worker_declaration_raw)
    for k,v in dict(plan=plan,counter=counter,identity=identity,output_target=output_target,
            ledger_root=ledger_root,contract_json=raw,_state=state).items():object.__setattr__(result,k,v)
    result.check();return result


def _decision(contract,raw,expected_sha256):
    _require(type(raw) is bytes and 0<len(raw)<=16384 and policy._digest(expected_sha256)
        and _sha(raw)==expected_sha256,'EXTERNAL_FIRST_RETURN_DECISION_PIN_REQUIRED')
    d=_json(raw);c=_json(contract.contract_json)
    _require(type(d) is dict and set(d)==DECISION_FIELDS
        and d['schema']=='CH5_FIRST_RETURN_A_FINITE_DECISION_V1'
        and d['contract_sha256']==_sha(contract.contract_json) and d['owner_approved'] is True
        and type(d['attempts']) is int and d['attempts']==1 and d['stop_on_failure'] is True
        and d['automatic_retry'] is False and _canonical(d['limits'])==_canonical(c['limits'])
        and all(d[k] is False for k in FLAGS)
        and type(d['owner_quote']) is str and 0<len(d['owner_quote'])<=4096
        and type(d['date']) is str and re.fullmatch('[0-9]{4}-[0-9]{2}-[0-9]{2}',d['date']),
        'EXACT_EXTERNALLY_PINNED_FIRST_RETURN_DECISION_REQUIRED')


def reserve_first_return_attempt(contract,*,decision_raw,expected_decision_sha256):
    """Consume one fixed-file attempt before any worker/Job acquisition.

    Caller must obtain the expected decision digest through an authorized trust
    channel. Parsing a matching JSON does not authenticate an Owner. Existing or
    partial files remain consumed; no rollback, overwrite or alternate ledger.
    """
    _require(type(contract) is FirstReturnAttemptContract and contract._state['status']=='PREPARED',
        'UNUSED_FIRST_RETURN_ATTEMPT_CONTRACT_REQUIRED')
    contract.check();_decision(contract,decision_raw,expected_decision_sha256)
    a=contract._state;d=_json(contract.contract_json)
    raw=_canonical(dict(schema='CH5_FIRST_RETURN_FIXED_ATTEMPT_RESERVATION_V1',
        status='RESERVED_NOT_RUNTIME_ADMISSION',contract_sha256=_sha(contract.contract_json),
        decision_sha256=expected_decision_sha256,scope_sha256=d['scope_sha256'],
        original_packet_sha256=d['original_packet_sha256'],counter_identity_sha256=_sha(a['identity_json'])))
    a.update(status='RESERVATION_ATTEMPTED',decision_sha256=expected_decision_sha256,decision_raw=decision_raw)
    try:
        path=contract.ledger_root/d['reservation_filename']
        if a['output_allocation_raw'] is None:
            with path.open('xb') as f:
                contract.check()
                _require(f.write(raw)==len(raw),'FIRST_RETURN_RESERVATION_PARTIAL_WRITE_RETAINED')
                f.flush();os.fsync(f.fileno())
        else:
            _require(a['output_budget'] is not None,'BOUND_FIRST_RETURN_OUTPUT_BUDGET_REQUIRED')
            a['output_budget'].write('fixed_attempt',raw)
        contract.check()
        _require(_read_reservation(contract)==raw,'FIRST_RETURN_RESERVATION_READBACK_CHANGED')
        a.update(status='RESERVED',reservation_raw=raw,reservation_sha256=_sha(raw))
    except BaseException as error:
        a.update(status='STOPPED',failure=type(error).__name__+':'+str(error));raise
    return contract.snapshot()


def consume_first_return_saved_inputs(contract):
    """One scoped handover of the same saved request; never dispatch the HA backend."""
    _require(type(contract) is FirstReturnAttemptContract and contract._state['status']=='RESERVED',
        'DURABLY_RESERVED_FIRST_RETURN_ATTEMPT_REQUIRED')
    a=contract._state
    try:
        contract.check();d=_json(contract.contract_json)
        _require(_read_reservation(contract)==a['reservation_raw'],
            'FIRST_RETURN_RESERVATION_READBACK_CHANGED')
        a['status']='SAVED_INPUTS_CONSUMED_NOT_RUNTIME_ADMISSION'
        return contract.plan.request
    except BaseException as error:
        a.update(status='STOPPED',failure=type(error).__name__+':'+str(error));raise


def require_first_return_saved_inputs_consumed(contract,counter,identity,worker_declaration_raw):
    """Pre-acquisition check for the native adapter; still no OS qualification."""
    _require(type(contract) is FirstReturnAttemptContract
        and contract._state['status']=='SAVED_INPUTS_CONSUMED_NOT_RUNTIME_ADMISSION',
        'FIRST_RETURN_RESERVED_AND_CONSUMED_INPUTS_REQUIRED')
    contract.check();d=_json(contract.contract_json)
    _require(contract.counter is counter and contract.identity is identity
        and type(worker_declaration_raw) is bytes
        and _sha(worker_declaration_raw)==d['worker_declaration_sha256'],
        'FIRST_RETURN_NATIVE_COUNTER_OR_DECLARATION_CHANGED')
    _require(_read_reservation(contract)
        ==contract._state['reservation_raw'],'FIRST_RETURN_RESERVATION_READBACK_CHANGED')


def bind_first_return_output_budget(contract,budget):
    from .outer_first_return_output_budget import FirstReturnOutputBudget
    _require(type(contract) is FirstReturnAttemptContract and contract._state['status']=='PREPARED'
        and contract._state['output_budget'] is None and type(budget) is FirstReturnOutputBudget
        and budget.actor=='parent' and contract._state['output_allocation_raw'] is not None
        and budget.allocation_raw==contract._state['output_allocation_raw'],'EXACT_UNUSED_PARENT_OUTPUT_BUDGET_REQUIRED')
    contract.check();budget.check();contract._state['output_budget']=budget


def _read_reservation(contract):
    a=contract._state;d=_json(contract.contract_json)
    if a['output_allocation_raw'] is None:
        return _bounded_regular_read(contract.ledger_root/d['reservation_filename'],16384)
    budget=a['worker_output_budget'] if a['worker_output_budget'] is not None else a['output_budget']
    _require(budget is not None,'BOUND_FIRST_RETURN_OUTPUT_BUDGET_REQUIRED')
    return budget.read('fixed_attempt',limit=8192 if a['worker_output_budget'] is not None else 16384)


def execute_first_return_attempt(contract):
    _require(type(contract) is FirstReturnAttemptContract,'EXACT_FIRST_RETURN_ATTEMPT_CONTRACT_REQUIRED')
    raise ValueError('FIRST_RETURN_PROTECTED_SCIENTIFIC_DISPATCH_NOT_INSTALLED')
