"""Bind the unchanged external phase sequencer to declared counter metadata.

Tests use opaque labels only. No original HA backend, worker launcher, output
writer, numerical import, scientific acceptance or Owner authority is made.
"""
from dataclasses import dataclass, field
import json

from . import outer_ha_blackbox_executor as executor
from . import outer_counter_replay as counters


def _require(ok, code):
    if not ok: raise ValueError(code)


def _request_key(request):
    return (id(request), id(request.inputs), id(request.inputs.wage_record), id(request.context),
            request.context.context_id, tuple(request.context.province_order), request.origin_index)


def _key(counter, identity, request):
    return counters._canonical(dict(identity=json.loads(counters._identity_bytes(identity)),
        counter_seed_sha256=counter._seed, declared_limits=dict(counter._limits),
        event_limit=counter._event_limit, request_key=_request_key(request)))


@dataclass
class _PhaseState:
    counter: object
    identity: object
    request: object
    key_json: bytes
    status: str = 'PREPARED'
    failure: object = None
    rows: list = field(default_factory=list)


@dataclass(frozen=True)
class WorkerPhaseSnapshot:
    reply: object
    events: tuple
    phase_records: tuple
    receipt_json: bytes
    counter_snapshot: object


@dataclass(frozen=True, init=False)
class WorkerPhaseBinding:
    counter: object
    identity: object
    request: object
    _state: _PhaseState = field(repr=False)

    def __init__(self, *_args, **_kwargs): raise ValueError('WORKER_PHASE_BINDING_FACTORY_REQUIRED')
    @property
    def status(self): return self._state.status

    def _check(self):
        a = self._state
        _require(self.counter is a.counter and self.identity is a.identity and self.request is a.request,
                 'WORKER_PHASE_ORIGINAL_OBJECT_CHANGED')
        _require(a.counter._identity is a.identity and a.counter._status == 'OPEN'
                 and getattr(a.counter, '_worker_phase_owner', None) is self
                 and _key(a.counter, a.identity, a.request) == a.key_json, 'WORKER_PHASE_REQUEST_OR_COUNTER_CHANGED')

    def _terminal(self, error):
        a = self._state
        if a.status != 'STOPPED': a.status = 'STOPPED'; a.failure = type(error).__name__+':'+str(error)
        if a.counter._status == 'OPEN':
            try: a.counter._stop(a.failure)
            except counters.CounterReplayStopped: pass

    def snapshot(self, reply=None, events=()):
        a = self._state; counter = a.counter.snapshot()
        rows = tuple(counters._canonical(dict(phase=r['phase'], attempt_sequence=r['token'].attempt_sequence,
            physically_returned=r['returned'], identity_validated=r['validated'])) for r in a.rows)
        raw = counters._canonical(dict(scope='OPAQUE_WORKER_PHASE_COUNTER_BINDING_NOT_RUNTIME_ADMISSION',
            status=a.status, failure=a.failure, binding_sha256=counters._sha(a.key_json),
            phase_records_sha256=counters._sha(b''.join(rows)), phase_count=len(rows),
            counter_head_sha256=counter.last_event_sha256, scientific_return_validated=False,
            same_record_output_saved=False, actual_HA_backend_qualified=False,
            **dict.fromkeys(counters.FALSE_FLAGS, False)))
        return WorkerPhaseSnapshot(reply, tuple(events), rows, raw, counter)


def prepare_worker_phase_binding(counter, identity, request, *, expected_execution_sha256, expected_source_manifest_sha256):
    identity_json = counters._identity_bytes(identity)
    _require(type(counter) is counters._CounterReplay and counter._identity is identity
             and counter._identity_json == identity_json, 'SAME_WORKER_COUNTER_IDENTITY_REQUIRED')
    _require(type(expected_execution_sha256) is str and type(expected_source_manifest_sha256) is str
             and identity.execution_sha256 == expected_execution_sha256
             and identity.source_manifest_sha256 == expected_source_manifest_sha256, 'WORKER_PHASE_SOURCE_EXECUTION_PIN_CHANGED')
    _require(type(request.origin_index) is int and request.origin_index == identity.origin_index == 0
             and request.context.context_id == identity.context_id and type(request.context.province_order) is tuple
             and request.inputs.wage_record is not None, 'SAME_A_ZERO_REQUEST_CONTEXT_AND_RECORD_REQUIRED')
    _require(counter._status == 'OPEN' and len(counter._active) == 1 and counter._phase_index == 0
             and counter._entries[counter._active[0]]['operation'] == 'worker'
             and all(counter._requested['phase.'+p] == 0 for p in counters.PHASES), 'UNUSED_ROOT_WORKER_PHASE_SEGMENT_REQUIRED')
    _require(getattr(counter, '_worker_phase_owner', None) is None, 'WORKER_PHASE_COUNTER_ALREADY_BOUND')
    result = object.__new__(WorkerPhaseBinding); state = _PhaseState(counter, identity, request, _key(counter, identity, request))
    for k, v in dict(counter=counter, identity=identity, request=request, _state=state).items(): object.__setattr__(result,k,v)
    counter._worker_phase_owner = result
    return result


def execute_worker_phase_binding(binding):
    _require(type(binding) is WorkerPhaseBinding, 'EXACT_WORKER_PHASE_BINDING_REQUIRED')
    raise ValueError('WORKER_PHASE_RUNTIME_NOT_ADMITTED')


def _method_key(method):
    function = getattr(method, '__func__', method)
    return (getattr(method, '__self__', None), function, getattr(function, '__code__', None))


class _CounterPhaseBackend:
    def __init__(self, binding, backend, sample_provider):
        self.binding = binding; self.backend = backend; self.samples = sample_provider; self.pending = None
        names = ('prepare', 'check_identity', *executor.PHASES)
        self.methods = {name:getattr(backend,name) for name in names}
        _require(all(callable(fn) for fn in self.methods.values()) and callable(sample_provider), 'EXPLICIT_PHASE_BACKEND_AND_SAMPLES_REQUIRED')
        self.method_keys = {name:_method_key(fn) for name, fn in self.methods.items()}

    def _guard(self):
        self.binding._check()
        for name, key in self.method_keys.items():
            now = _method_key(getattr(self.backend, name))
            _require(all(a is b for a,b in zip(now,key)), 'WORKER_PHASE_BACKEND_METHOD_CHANGED')

    def prepare(self, request):
        self._guard(); _require(request is self.binding.request, 'WORKER_PHASE_REQUEST_REPLACED')
        self.methods['prepare'](request); self._guard()

    def check_identity(self):
        self._guard(); self.methods['check_identity'](); self._guard()
        if self.pending is not None:
            token, phase, value, row = self.pending
            if phase == 'hjb':
                _require(type(value.converged) is bool and value.converged
                         and getattr(getattr(value,'post_convergence_operator',None),'full',None) is not None,
                         'ORIGINAL_HJB_NOT_CONVERGED_OR_FORMAL_POST_MISSING')
            if phase == 'reply':
                _require(value.request is self.binding.request and value.initializer_inputs is self.binding.request.inputs
                         and value.hjb_inputs is self.binding.request.inputs, 'REPLY_SAME_REQUEST_INPUTS_REQUIRED')
            self.binding.counter.validate_return(token, identity=self.binding.identity, sample=self.samples())
            row['validated'] = True; self.pending = None

    def __getattr__(self, phase):
        if phase not in executor.PHASES: raise AttributeError(phase)
        def call(request, *args):
            self._guard(); _require(self.pending is None and request is self.binding.request, 'WORKER_PHASE_PENDING_RETURN_OR_REQUEST_CHANGED')
            ledger = self.binding.counter; identity = self.binding.identity
            token = ledger.attempt('phase.'+phase, identity=identity, sample=self.samples())
            row = dict(phase=phase, token=token, returned=False, validated=False); self.binding._state.rows.append(row)
            value = self.methods[phase](request, *args); row['returned'] = True
            ledger.normal_return(token, identity=identity, sample=self.samples())
            self.pending = (token, phase, value, row)
            return value
        return call


class WorkerPhaseStopped(RuntimeError):
    def __init__(self, reason, snapshot):
        super().__init__(reason); self.snapshot = snapshot


def _execute_worker_phase_binding(binding, *, backend, sample_provider):
    """Reuse the original sequencer; opaque substitutes only in this slice."""
    _require(type(binding) is WorkerPhaseBinding and binding.status == 'PREPARED', 'WORKER_PHASE_BINDING_ALREADY_CONSUMED')
    a = binding._state; a.status = 'ATTEMPTED'
    try:
        binding._check(); wrapped = _CounterPhaseBackend(binding, backend, sample_provider)
        reply, events = executor._drive_origin_phases(wrapped, binding.request)
        wrapped._guard()
        _require(wrapped.pending is None and len(a.rows) == 6 and all(r['validated'] for r in a.rows), 'INCOMPLETE_WORKER_PHASE_METADATA')
        a.status = 'RETURNED_NOT_WORKER_ACCEPTED'
        return binding.snapshot(reply, events)
    except Exception as error:
        binding._terminal(error)
        raise WorkerPhaseStopped(str(error), binding.snapshot(events=getattr(error,'events',()))) from error
