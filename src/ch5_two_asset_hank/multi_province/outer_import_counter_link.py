"""Toy bundle import callbacks linked to one synthetic counter identity.

Samples remain caller supplied. No worker, native observer, OS enforcement,
science dispatcher or runtime permission is provided. A bound import segment
does not complete the counter's six HA phases or its worker lifecycle.
"""
from dataclasses import dataclass, field
import json

from . import outer_counter_replay as counters
from . import outer_source_bundle as bundles

FALSE_FLAGS=tuple(dict.fromkeys((*counters.FALSE_FLAGS,*bundles.bindings.FALSE_FLAGS)))


def _require(ok,code):
    if not ok:raise ValueError(code)


@dataclass
class _LinkState:
    plan: object
    ledger: object
    identity: object
    identity_json: bytes
    counter_seed: str
    bundle_sha256: str
    samples: object
    status: str='PREPARED'
    failure: object=None
    bundle: object=None
    pending: object=None
    rows: list=field(default_factory=list)


@dataclass(frozen=True)
class ImportCounterSnapshot:
    status: str
    failure: object
    receipt_json: bytes
    import_records: tuple
    counter_snapshot: object
    consumer_ready: bool=field(default=False,init=False)
    runtime_admitted: bool=field(default=False,init=False)
    scientific_acceptance: bool=field(default=False,init=False)
    FORMAL_SOURCE_FREEZE: bool=field(default=False,init=False)
    formal_ha_accepted: bool=field(default=False,init=False)
    Results: bool=field(default=False,init=False)
    model_activation: bool=field(default=False,init=False)
    REAL_GE: bool=field(default=False,init=False)
    live_counts_enforced: bool=field(default=False,init=False)
    complete_native_inventory: bool=field(default=False,init=False)
    complete_module_dependency_closure: bool=field(default=False,init=False)


@dataclass(frozen=True,init=False)
class ImportCounterLink:
    bundle_plan: object
    counter: object
    identity: object
    _state: _LinkState

    def __init__(self,*_args,**_kwargs):raise ValueError('IMPORT_COUNTER_LINK_FACTORY_REQUIRED')
    @property
    def status(self):return self._state.status
    @property
    def failure(self):return self._state.failure
    @property
    def bundle(self):return self._state.bundle

    def _assert_link(self):
        a=self._state
        _require(self.bundle_plan is a.plan and self.counter is a.ledger and self.identity is a.identity,
                 'IMPORT_LINK_OBJECT_CHANGED')
        _require(a.ledger._identity is a.identity and counters._identity_bytes(a.identity)==a.identity_json
                 and a.ledger._seed==a.counter_seed and getattr(a.ledger,'_import_counter_owner',None) is self,
                 'IMPORT_LINK_COUNTER_IDENTITY_CHANGED')
        _require(a.ledger._status=='OPEN' and a.ledger._active
                 and a.ledger._entries[a.ledger._active[0]]['operation']=='worker',
                 'IMPORT_LINK_ACTIVE_WORKER_REQUIRED')
        bundles._check_plan(a.plan)
        _require(bundles.bindings._sha(bundles._key(a.plan))==a.bundle_sha256,'IMPORT_LINK_BUNDLE_DECLARATION_CHANGED')
        if a.plan.status in ('ATTEMPTED','RETURNED'):
            _require(a.plan._attempt.import_observer is self,'IMPORT_LINK_SOURCE_OBSERVER_CHANGED')

    def _terminal(self,error):
        a=self._state
        if a.status!='STOPPED':
            a.status='STOPPED';a.failure=type(error).__name__+':'+str(error)
        if a.plan._attempt.status!='STOPPED':
            a.plan._attempt.status='STOPPED'
            if a.plan._attempt.failure is None:a.plan._attempt.failure=a.failure
        if a.ledger._status=='OPEN':
            try:a.ledger._stop(a.failure)
            except counters.CounterReplayStopped:pass

    def _sample(self):
        try:sample=self._state.samples()
        except Exception as error:raise ValueError('IMPORT_COUNTER_SAMPLE_PROVIDER_FAILED') from error
        _require(type(sample) is counters.CounterSample,'EXACT_IMPORT_COUNTER_SAMPLE_REQUIRED')
        return sample

    def on_import_attempt(self,context):
        a=self._state
        try:
            _require(a.status in ('LOADING','BOUND') and a.pending is None,'IMPORT_LINK_REENTRY_OR_TERMINAL')
            self._assert_link()
            if a.bundle is not None:a.bundle.check()
            token=a.ledger.attempt('module_import',identity=a.identity,sample=self._sample())
            row=dict(ticket=token,context_json=bundles.bindings._canonical(context),raw=None,
                returned=False,validated=False,completed_callback=False)
            a.rows.append(row);a.pending=row
            return token
        except Exception as error:
            self._terminal(error);raise

    def on_import_return(self,token,raw):
        a=self._state
        try:
            self._assert_link();row=a.pending
            _require(row is not None and row['ticket'] is token and type(raw) is bytes,'IMPORT_LINK_RETURN_TICKET_CHANGED')
            event=json.loads(raw)
            context={k:event[k] for k in ('requester','name','level','fromlist')}
            _require(bundles.bindings._canonical(context)==row['context_json'],'IMPORT_LINK_EVENT_CONTEXT_CHANGED')
            row['raw']=raw
            a.ledger.normal_return(token,identity=a.identity,sample=self._sample());row['returned']=True
            if a.bundle is not None:
                a.bundle.check()
                a.ledger.validate_return(token,identity=a.identity,sample=self._sample());row['validated']=True
            row['completed_callback']=True;a.pending=None
        except Exception as error:
            self._terminal(error);raise

    def on_import_failure(self,token,error):
        # Do not mask the original source/counter failure or invent a RETURN.
        self._terminal(error)

    def check(self):
        a=self._state
        _require(a.status=='BOUND','IMPORT_LINK_TERMINAL_OR_NOT_BOUND:'+str(a.failure))
        try:
            self._assert_link();a.bundle.check()
            expected=tuple(r['raw'] for r in a.rows if r['completed_callback'])
            _require(a.pending is None and expected==a.bundle.import_events,'IMPORT_LINK_JOURNAL_MISMATCH')
            receipt=json.loads(a.ledger.snapshot().receipt_json)
            _require(receipt['requested_attempts']['module_import']==len(a.rows)
                     and receipt['normal_returns']['module_import']==sum(r['returned'] for r in a.rows)
                     and receipt['validated_returns']['module_import']==sum(r['validated'] for r in a.rows),
                     'IMPORT_LINK_COUNTER_JOURNAL_MISMATCH')
        except Exception as error:
            self._terminal(error);raise

    def snapshot(self):
        a=self._state;counter=a.ledger.snapshot()
        rows=tuple(bundles.bindings._canonical(dict(context=json.loads(r['context_json']),
            attempt_sequence=r['ticket'].attempt_sequence,returned=r['returned'],validated=r['validated'],
            callback_completed=r['completed_callback'],import_event_sha256=bundles.bindings._sha(r['raw']) if r['raw'] is not None else None))
            for r in a.rows)
        receipt=bundles.bindings._canonical(dict(scope='TOY_IMPORT_COUNTER_LINK_NOT_RUNTIME_ADMISSION',
            status=a.status,failure=a.failure,bundle_declaration_sha256=a.bundle_sha256,
            counter_seed_sha256=a.counter_seed,counter_head_sha256=counter.last_event_sha256,
            counter_status=counter.status,source_bundle_status=a.plan.status,
            records_sha256=bundles.bindings._sha(b''.join(rows)),record_count=len(rows),
            telemetry_is_injected_not_OS_observed=True,worker_lifecycle_completed=False,
            **dict.fromkeys(FALSE_FLAGS,False)))
        return ImportCounterSnapshot(a.status,a.failure,receipt,rows,counter)


def prepare_import_counter_link(bundle_plan,counter,identity,*,expected_source_manifest_sha256,
        expected_execution_sha256,expected_bundle_declaration_sha256,sample_provider):
    """Bind metadata only; create no event, import, callback sample or run claim."""
    _require(type(bundle_plan) is bundles.PreparedSourceBundle and bundle_plan.status=='PREPARED',
             'UNUSED_SOURCE_BUNDLE_PREPARATION_REQUIRED')
    bundles._check_plan(bundle_plan)
    _require(all(type(v) is str and len(v)==64 and all(ch in '0123456789abcdef' for ch in v)
                 for v in (expected_source_manifest_sha256,expected_execution_sha256,expected_bundle_declaration_sha256)),
             'EXACT_IMPORT_COUNTER_PINS_REQUIRED')
    _require(type(counter) is counters._CounterReplay and counter._identity is identity,
             'SAME_COUNTER_IDENTITY_OBJECT_REQUIRED')
    identity_json=counters._identity_bytes(identity)
    _require(identity_json==counter._identity_json and identity.source_manifest_sha256==expected_source_manifest_sha256
             and identity.execution_sha256==expected_execution_sha256,'IMPORT_COUNTER_SOURCE_OR_EXECUTION_PIN_MISMATCH')
    bundle_sha=bundles.bindings._sha(bundles._key(bundle_plan))
    _require(bundle_sha==expected_bundle_declaration_sha256,'IMPORT_COUNTER_BUNDLE_PIN_MISMATCH')
    _require(counter._status=='OPEN' and len(counter._active)==1
             and counter._entries[counter._active[0]]['operation']=='worker'
             and counter._requested['module_import']==0,'OPEN_ROOT_WORKER_SEGMENT_REQUIRED')
    _require(getattr(counter,'_import_counter_owner',None) is None,'COUNTER_IMPORT_LINK_ALREADY_BOUND')
    _require(callable(sample_provider),'EXPLICIT_IMPORT_SAMPLE_PROVIDER_REQUIRED')
    link=object.__new__(ImportCounterLink)
    state=_LinkState(bundle_plan,counter,identity,identity_json,counter._seed,bundle_sha,sample_provider)
    for key,value in dict(bundle_plan=bundle_plan,counter=counter,identity=identity,_state=state).items():object.__setattr__(link,key,value)
    counter._import_counter_owner=link
    return link


def execute_import_counter_link(link):
    _require(type(link) is ImportCounterLink,'EXACT_IMPORT_COUNTER_LINK_REQUIRED')
    raise ValueError('IMPORT_COUNTER_RUNTIME_NOT_ADMITTED')


def _execute_import_counter_link(link):
    """Private toy-only use in this task; no science or real worker dispatch."""
    _require(type(link) is ImportCounterLink and link.status=='PREPARED','IMPORT_COUNTER_LINK_ALREADY_CONSUMED')
    a=link._state;a.status='LOADING'
    try:
        link._assert_link()
        a.bundle=bundles._execute_prepared_bundle(a.plan,_import_observer=link)
        _require(a.status=='LOADING','IMPORT_COUNTER_SOURCE_FAILURE_CAUGHT')
        a.bundle.check()
        _require(tuple(r['raw'] for r in a.rows if r['completed_callback'])==a.bundle.import_events,
                 'INITIAL_IMPORT_COUNTER_JOURNAL_MISMATCH')
        for row in a.rows:
            a.ledger.validate_return(row['ticket'],identity=a.identity,sample=link._sample());row['validated']=True
        a.status='BOUND';link.check();return link
    except Exception as error:
        link._terminal(error);raise
