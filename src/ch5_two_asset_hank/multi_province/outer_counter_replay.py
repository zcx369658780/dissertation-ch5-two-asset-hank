"""Bounded synthetic-event replay, never a dispatcher or runtime permission.

Telemetry and events are supplied declarations, not independently observed
process activity. This primitive neither calls science nor monitors/terminates
a worker. Real budgets, native coverage and protected OS enforcement remain
outside this module. Recreating a replay is not a new scientific run claim.
"""
from dataclasses import dataclass, field
import hashlib
import json
from types import MappingProxyType
import uuid

SCOPE = 'SYNTHETIC_EVENT_REPLAY_ONLY_NOT_RUNTIME_ADMISSION'
PHASES = ('initializer', 'hjb', 'kfe', 'aggregate', 'at_tax', 'reply')
LIMIT_KEYS = ('workers', 'wall_clock_seconds', 'process_commit_bytes', 'root_solve_entries',
    'residual_evaluations', 'effective_return_entries', 'hjb_iterations', 'sparse_solver_entries',
    'native_subcalls', 'source_file_bytes_read', 'array_bytes_copied',
    'serialization_and_digest_bytes', 'output_bytes_written', 'output_bytes_read', 'output_file_count')
FIRST_RETURN_FINITE_KEYS = ('workers', 'wall_clock_seconds', 'process_commit_bytes',
    'output_bytes_written', 'output_bytes_read', 'output_file_count')
FIRST_RETURN_DEFERRED_KEYS = tuple(k for k in LIMIT_KEYS if k not in FIRST_RETURN_FINITE_KEYS)
DISCRETE = MappingProxyType(dict(worker='workers', root_solve='root_solve_entries',
    residual='residual_evaluations', effective_return='effective_return_entries',
    hjb_iteration='hjb_iterations', sparse_solve='sparse_solver_entries',
    native_subcall='native_subcalls', output_create='output_file_count'))
BYTE_OPERATIONS = MappingProxyType(dict(source_read='source_file_bytes_read', array_copy='array_bytes_copied',
    serialization_digest='serialization_and_digest_bytes', output_write='output_bytes_written',
    output_read='output_bytes_read'))
PHASE_OPERATIONS = tuple('phase.'+p for p in PHASES)
METADATA_OPERATIONS = ('module_import',)
OPERATIONS = tuple(DISCRETE) + tuple(BYTE_OPERATIONS) + PHASE_OPERATIONS + METADATA_OPERATIONS
FALSE_FLAGS = ('consumer_ready', 'runtime_admitted', 'scientific_acceptance', 'FORMAL_SOURCE_FREEZE',
    'formal_ha_accepted', 'Results', 'model_activation', 'REAL_GE',
    'live_counts_enforced', 'complete_native_inventory')


def _canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',', ':'),allow_nan=False).encode()


def _sha(raw): return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class CounterIdentity:
    context_id: str
    origin_index: int
    execution_sha256: str
    source_manifest_sha256: str
    binding_sha256: str
    worker_claim_sha256: str
    output_target_sha256: str
    grid_sha256: str


def _identity_bytes(identity):
    if type(identity) is not CounterIdentity:
        raise ValueError('EXACT_COUNTER_IDENTITY_REQUIRED')
    values={key:getattr(identity,key) for key in CounterIdentity.__dataclass_fields__}
    if not (type(identity.context_id) is str and 0 < len(identity.context_id) <= 128
            and type(identity.origin_index) is int and identity.origin_index >= 0):
        raise ValueError('EXPLICIT_CONTEXT_AND_ORIGIN_REQUIRED')
    for key,value in values.items():
        if key.endswith('_sha256') and not (type(value) is str and len(value)==64
                and all(c in '0123456789abcdef' for c in value)):
            raise ValueError('EXPLICIT_DECLARED_IDENTITY_DIGEST_REQUIRED')
    return _canonical(values)


@dataclass(frozen=True)
class CounterSample:
    elapsed_ns: int
    process_commit_bytes: int


@dataclass(frozen=True)
class CounterTicket:
    replay_id: str
    attempt_sequence: int
    operation: str


@dataclass(frozen=True)
class CounterReplaySnapshot:
    status: str
    stop_reason: object
    receipt_json: bytes
    events: tuple
    last_event_sha256: str
    consumer_ready: bool = field(default=False,init=False)
    runtime_admitted: bool = field(default=False,init=False)
    scientific_acceptance: bool = field(default=False,init=False)
    FORMAL_SOURCE_FREEZE: bool = field(default=False,init=False)
    formal_ha_accepted: bool = field(default=False,init=False)
    Results: bool = field(default=False,init=False)
    model_activation: bool = field(default=False,init=False)
    REAL_GE: bool = field(default=False,init=False)
    live_counts_enforced: bool = field(default=False,init=False)
    complete_native_inventory: bool = field(default=False,init=False)


class CounterReplayStopped(ValueError):
    """Terminal for this replay; caller can retain its immutable snapshot."""


class _CounterReplay:
    def __init__(self,*_args,**_kwargs):
        raise ValueError('COUNTER_REPLAY_FACTORY_REQUIRED')

    def _emit(self,event,**details):
        raw=_canonical(dict(sequence=len(self._events)+1,previous_sha256=self._head,
            event=event,identity_sha256=_sha(self._identity_json),
            elapsed_ns=self._elapsed_ns,peak_process_commit_bytes=self._peak,**details))
        self._events.append(raw);self._head=_sha(raw)

    def _stop(self,reason):
        if self._status=='OPEN':
            self._status='STOPPED';self._reason=reason
            self._emit('STOP',reason=reason)
        raise CounterReplayStopped(self._reason or 'REPLAY_SEALED')

    def _guard(self,identity,sample):
        if self._status!='OPEN':
            raise CounterReplayStopped(self._reason or 'REPLAY_SEALED')
        try:
            same=identity is self._identity and _identity_bytes(identity)==self._identity_json
        except ValueError:
            same=False
        if not same:self._stop('COUNTER_IDENTITY_CHANGED')
        if not (type(sample) is CounterSample and type(sample.elapsed_ns) is int
                and sample.elapsed_ns>=0 and type(sample.process_commit_bytes) is int
                and sample.process_commit_bytes>=0):self._stop('EXACT_NONNEGATIVE_TELEMETRY_REQUIRED')
        if self._elapsed_ns is not None and sample.elapsed_ns<self._elapsed_ns:
            self._stop('ELAPSED_TIME_REGRESSED')
        self._elapsed_ns=sample.elapsed_ns
        self._peak=max(self._peak or 0,sample.process_commit_bytes)
        if self._elapsed_ns>self._limits['wall_clock_seconds']*1_000_000_000:
            self._stop('WALL_CLOCK_LIMIT_EXCEEDED')
        if self._peak>self._limits['process_commit_bytes']:self._stop('PROCESS_COMMIT_LIMIT_EXCEEDED')
        # Keep a slot for STOP, including a denied ATTEMPT immediately before it.
        if len(self._events)>=self._event_limit-1:self._stop('EVENT_LIMIT_EXCEEDED')

    def observe(self,*,identity,sample):
        self._guard(identity,sample);self._emit('RESOURCE')

    def attempt(self,operation,*,identity,sample,amount=None):
        """Reserve supplied work before dispatch; this method dispatches nothing."""
        self._guard(identity,sample)
        if type(operation) is not str or operation not in OPERATIONS:self._stop('UNKNOWN_OPERATION')
        self._requested[operation]+=1
        metric=DISCRETE.get(operation) or BYTE_OPERATIONS.get(operation)
        if operation in BYTE_OPERATIONS:
            if type(amount) is not int or amount<0:self._stop('EXPLICIT_NONNEGATIVE_BYTE_AMOUNT_REQUIRED')
            charge=amount
        else:
            if amount is not None:self._stop('DISCRETE_CHARGE_CANNOT_BE_OVERRIDDEN')
            charge=1
        reason=None
        if operation=='worker':
            if self._entries or self._requested[operation]!=1:reason='WORKER_REENTRY_FORBIDDEN'
        elif not self._active or self._entries[self._active[0]]['operation']!='worker':
            reason='ACTIVE_WORKER_REQUIRED'
        elif operation in PHASE_OPERATIONS:
            if self._requested[operation]!=1 or self._phase_index>=len(PHASES) or len(self._active)!=1 \
                    or operation!=PHASE_OPERATIONS[self._phase_index]:reason='PHASE_REENTRY_OR_ORDER'
        elif operation in DISCRETE and operation!='output_create':
            if not any(self._entries[k]['operation'] in PHASE_OPERATIONS for k in self._active):
                reason='ACTIVE_SCIENTIFIC_PHASE_REQUIRED'
        if reason is None and metric and self._limits[metric] is not None \
                and self._reserved[metric]+charge>self._limits[metric]:
            reason='LIMIT_EXCEEDED:'+metric
        sequence=len(self._events)+1
        self._emit('ATTEMPT',operation=operation,amount=charge,metric=metric,allowed=reason is None)
        if reason:self._stop(reason)
        ticket=CounterTicket(self._replay_id,sequence,operation)
        self._entries[sequence]=dict(ticket=ticket,operation=operation,
            ticket_key=(self._replay_id,sequence,operation),state='ACTIVE',
            parent=self._active[-1] if self._active else None)
        self._active.append(sequence)
        if metric:self._reserved[metric]+=charge
        return ticket

    def _entry(self,ticket,state):
        if type(ticket) is not CounterTicket or type(ticket.attempt_sequence) is not int \
                or type(ticket.replay_id) is not str or type(ticket.operation) is not str:
            self._stop('EXACT_ATTEMPT_TICKET_REQUIRED')
        entry=self._entries.get(ticket.attempt_sequence)
        if not entry or entry['ticket'] is not ticket or entry['state']!=state:
            self._stop('FOREIGN_FORGED_OR_REPEATED_TICKET')
        if (ticket.replay_id,ticket.attempt_sequence,ticket.operation)!=entry['ticket_key']:
            self._stop('ATTEMPT_TICKET_CONTENT_CHANGED')
        return entry

    def normal_return(self,ticket,*,identity,sample):
        self._guard(identity,sample);entry=self._entry(ticket,'ACTIVE')
        if not self._active or self._active[-1]!=ticket.attempt_sequence:
            self._stop('PARENT_RETURN_BEFORE_CHILD')
        if any(e['parent']==ticket.attempt_sequence and e['state']!='VALIDATED' for e in self._entries.values()):
            self._stop('UNVALIDATED_CHILD_RETURN')
        if ticket.operation=='worker' and self._phase_index!=len(PHASES):
            self._stop('WORKER_RETURN_BEFORE_PHASES_COMPLETE')
        self._active.pop();entry['state']='RETURNED';self._returned[ticket.operation]+=1
        self._emit('RETURN',operation=ticket.operation,attempt_sequence=ticket.attempt_sequence)

    def validate_return(self,ticket,*,identity,sample):
        """Record a caller-declared validation, not independently proven lineage."""
        self._guard(identity,sample);entry=self._entry(ticket,'RETURNED')
        entry['state']='VALIDATED';self._validated[ticket.operation]+=1
        if ticket.operation in PHASE_OPERATIONS:self._phase_index+=1
        self._emit('VALIDATED_RETURN',operation=ticket.operation,attempt_sequence=ticket.attempt_sequence)

    def fail(self,ticket,reason,*,identity,sample):
        self._guard(identity,sample);self._entry(ticket,'ACTIVE')
        if self._active[-1]!=ticket.attempt_sequence:self._stop('FAILURE_TICKET_NOT_ACTIVE_TOP')
        if type(reason) is not str or not 0<len(reason)<=160:self._stop('FAILURE_CODE_REQUIRED')
        self._stop(reason)

    def finish(self,*,identity,sample):
        """Seal a complete declared phase replay; never grant scientific readiness."""
        self._guard(identity,sample)
        if self._active or self._phase_index!=len(PHASES) or self._validated['worker']!=1 \
                or any(e['state']!='VALIDATED' for e in self._entries.values()):
            self._stop('INCOMPLETE_DECLARED_REPLAY')
        self._emit('SEALED');self._status='SEALED'
        return self.snapshot()

    def snapshot(self):
        profile={} if self._first_return_profile is None else dict(
            first_return_profile=self._first_return_profile,
            checked_limit_keys=FIRST_RETURN_FINITE_KEYS,
            deferred_unenforced_limit_keys=FIRST_RETURN_DEFERRED_KEYS,
            observed_declarations_are_not_complete_counts=True,
            complete_byte_accounting=False)
        receipt=_canonical(dict(scope=SCOPE,replay_id=self._replay_id,status=self._status,
            stop_reason=self._reason,identity=json.loads(self._identity_json),
            declared_limits=dict(self._limits),event_limit=self._event_limit,
            requested_attempts=self._requested,reserved_totals=self._reserved,
            normal_returns=self._returned,validated_returns=self._validated,
            last_elapsed_ns=self._elapsed_ns,peak_process_commit_bytes=self._peak,
            chain_seed_sha256=self._seed,last_event_sha256=self._head,event_count=len(self._events),
            replay_limits_checked=self._first_return_profile is None,
            metadata_operations_without_native_charge=METADATA_OPERATIONS,
            **profile,**dict.fromkeys(FALSE_FLAGS,False)))
        return CounterReplaySnapshot(self._status,self._reason,receipt,tuple(self._events),self._head)


def prepare_counter_replay(identity,limits,*,event_limit):
    """Require every explicit synthetic limit; null never means unlimited/zero."""
    identity_json=_identity_bytes(identity)
    if type(limits) is not dict or set(limits)!=set(LIMIT_KEYS) or not all(
            type(v) is int and v>=0 for v in limits.values()):
        raise ValueError('ALL_EXPLICIT_NONNEGATIVE_INTEGER_LIMITS_REQUIRED')
    return _make_counter_replay(identity,identity_json,limits,event_limit,None)


def _prepare_first_return_replay(identity,limits,*,event_limit,policy_binding_sha256):
    """Private partial declaration profile, never a finite Owner grant or OS monitor."""
    identity_json=_identity_bytes(identity)
    if not (type(limits) is dict and set(limits)==set(LIMIT_KEYS)
            and all(type(limits[k]) is int and limits[k]>0 for k in FIRST_RETURN_FINITE_KEYS)
            and limits['workers']==1 and all(limits[k] is None for k in FIRST_RETURN_DEFERRED_KEYS)):
        raise ValueError('FIRST_RETURN_SIX_FINITE_NINE_DEFERRED_LIMITS_REQUIRED')
    if not (type(policy_binding_sha256) is str and len(policy_binding_sha256)==64
            and all(c in '0123456789abcdef' for c in policy_binding_sha256)):
        raise ValueError('FIRST_RETURN_POLICY_BINDING_DIGEST_REQUIRED')
    profile=dict(scope='FIRST_RETURN_A_DECLARED_PARTIAL_LIMITS_NOT_RUN_AUTHORITY',
        policy_binding_sha256=policy_binding_sha256)
    return _make_counter_replay(identity,identity_json,limits,event_limit,profile)


def _make_counter_replay(identity,identity_json,limits,event_limit,profile):
    if type(event_limit) is not int or event_limit<2:
        raise ValueError('EXPLICIT_EVENT_LIMIT_WITH_STOP_CAPACITY_REQUIRED')
    replay=object.__new__(_CounterReplay)
    replay._identity=identity;replay._identity_json=identity_json
    replay._limits=MappingProxyType(dict(limits));replay._event_limit=event_limit
    replay._first_return_profile=profile
    replay._replay_id=uuid.uuid4().hex;replay._status='OPEN';replay._reason=None
    replay._events=[];replay._entries={};replay._active=[];replay._phase_index=0
    replay._requested=dict.fromkeys(OPERATIONS,0);replay._returned=dict.fromkeys(OPERATIONS,0)
    replay._validated=dict.fromkeys(OPERATIONS,0)
    replay._reserved=dict.fromkeys((k for k in LIMIT_KEYS if k not in
        ('wall_clock_seconds','process_commit_bytes')),0)
    replay._elapsed_ns=None;replay._peak=None
    seed=dict(scope=SCOPE,replay_id=replay._replay_id,
        identity=json.loads(identity_json),limits=dict(limits),event_limit=event_limit)
    if profile is not None:seed['first_return_profile']=profile
    replay._seed=_sha(_canonical(seed))
    replay._head=replay._seed
    return replay
