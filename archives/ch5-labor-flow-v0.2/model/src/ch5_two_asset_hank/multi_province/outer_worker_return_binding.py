"""Offline root/output composition; no OS/scientific backend or run admission.

Synthetic completion records declared root returns, never actual worker proof.
Output bytes use the existing C/g capsule without changing HA or normalization.
"""
from dataclasses import dataclass, field
import json

from . import outer_worker_phase_binding as phases
from . import outer_origin_output_binding as outputs
from . import outer_artifact_byte_meter as accounting

counters = phases.counters
SCOPE = 'DECLARED_WORKER_ROOT_OUTPUT_INTEGRATION_NOT_RUNTIME_ADMISSION'
MISSING_ARTIFACTS = (
    'actual frozen grid artifact and byte identity',
    'current source/module/import/capsule and same-record worker runtime proof',
    'trusted global Owner claim ledger and durable finite consumption proof',
    'actual OS Job/process identity, timing, limits and verified cleanup',
    'complete effective-return/native and byte-accounting coverage',
    'actual same-record worker root return and raw C/g output',
    'strict scientific reference and acceptance thresholds',
)
OWNER_DECISIONS = (
    'real p, units and labor incentive values',
    'RP and outer economic stopping criteria',
    'strict scientific acceptance criteria',
    'prospective finite grid/scientific run scope and all applicable budgets',
)


def _require(ok, code):
    if not ok: raise ValueError(code)


def _key(phase, target, ticket):
    identity = phase.identity; plan = target.plan
    _require(phase.counter._identity is identity
             and phase.counter._identity_json == counters._identity_bytes(identity)
             and phases._key(phase.counter, identity, phase.request) == phase._state.key_json,
             'WORKER_RETURN_COUNTER_CONFIGURATION_CHANGED')
    _require(plan.request is phase.request and plan.binding.record is phase.request.inputs.wage_record,
             'ROOT_OUTPUT_SAME_REQUEST_RECORD_REQUIRED')
    _require(identity.execution_sha256 == plan.execution_sha256
             and identity.source_manifest_sha256 == outputs._sha(plan.source_plan)
             and identity.binding_sha256 == plan.binding.binding_sha256
             and identity.output_target_sha256 == outputs._sha(target.identity_json)
             and identity.grid_sha256 == plan.request.context.grid_sha256,
             'ROOT_OUTPUT_COUNTER_PINS_MISMATCH')
    return counters._canonical(dict(phase_key_sha256=outputs._sha(phase._state.key_json),
        target_sha256=outputs._sha(target.identity_json),
        root_ticket=(ticket.replay_id, ticket.attempt_sequence, ticket.operation)))


@dataclass
class _ReturnState:
    phase: object
    target: object
    ticket: object
    key_json: bytes
    status: str = 'PREPARED'
    failure: object = None
    phase_snapshot: object = None
    output: object = None
    root_physically_returned: bool = False


@dataclass(frozen=True)
class WorkerReturnSnapshot:
    output: object
    phase_snapshot: object
    counter_snapshot: object
    receipt_json: bytes


@dataclass(frozen=True, init=False)
class WorkerReturnBinding:
    phase_binding: object
    output_target: object
    _state: _ReturnState = field(repr=False)

    def __init__(self, *_args, **_kwargs): raise ValueError('WORKER_RETURN_FACTORY_REQUIRED')
    @property
    def status(self): return self._state.status

    def _check(self):
        a = self._state
        _require(self.phase_binding is a.phase and self.output_target is a.target
                 and getattr(a.phase.counter, '_worker_return_owner', None) is self,
                 'WORKER_RETURN_OBJECT_CHANGED')
        a.phase._check(); outputs._check_target(a.target)
        _require(_key(a.phase, a.target, a.ticket) == a.key_json
                 and a.phase.counter._entries[a.ticket.attempt_sequence]['ticket'] is a.ticket,
                 'WORKER_RETURN_BINDING_CHANGED')

    def snapshot(self):
        a = self._state; counter = a.phase.counter.snapshot()
        receipt = counters._canonical(dict(scope=SCOPE, status=a.status, failure=a.failure,
            binding_sha256=outputs._sha(a.key_json), counter_head_sha256=counter.last_event_sha256,
            root_physically_returned=a.root_physically_returned,
            declared_output_artifact_sha256=None if a.output is None else a.output.artifact_sha256,
            actual_worker_root_verified=False, output_io_declarations_are_complete_native_counts=False,
            **dict.fromkeys(counters.FALSE_FLAGS, False)))
        return WorkerReturnSnapshot(a.output, a.phase_snapshot, counter, receipt)


def prepare_worker_return_binding(phase_binding, output_target):
    """Pin an unused declared root and the original pending output target."""
    _require(type(phase_binding) is phases.WorkerPhaseBinding
             and type(output_target) is outputs.OriginOutputTarget, 'EXACT_PHASE_AND_OUTPUT_TARGET_REQUIRED')
    phase_binding._check(); outputs._check_target(output_target)
    counter = phase_binding.counter
    _require(phase_binding.status == 'PREPARED' and len(counter._active) == 1
             and counter._phase_index == 0, 'UNUSED_ROOT_OUTPUT_SEGMENT_REQUIRED')
    ticket = counter._entries[counter._active[0]]['ticket']
    _require(ticket.operation == 'worker' and counter._entries[ticket.attempt_sequence]['state'] == 'ACTIVE',
             'ORIGINAL_ACTIVE_ROOT_TICKET_REQUIRED')
    _require(getattr(counter, '_worker_return_owner', None) is None, 'WORKER_RETURN_ALREADY_BOUND')
    key = _key(phase_binding, output_target, ticket)
    result = object.__new__(WorkerReturnBinding)
    for k, v in dict(phase_binding=phase_binding, output_target=output_target,
            _state=_ReturnState(phase_binding, output_target, ticket, key)).items(): object.__setattr__(result, k, v)
    counter._worker_return_owner = result
    return result


def execute_worker_return_binding(binding):
    _require(type(binding) is WorkerReturnBinding, 'EXACT_WORKER_RETURN_BINDING_REQUIRED')
    raise ValueError('WORKER_ROOT_OUTPUT_RUNTIME_NOT_ADMITTED')


class WorkerReturnStopped(RuntimeError):
    def __init__(self, reason, snapshot):
        super().__init__(reason); self.snapshot = snapshot


def _execute_worker_return_binding(binding, *, backend, sample_provider, np,byte_meter=None,output_budget=None):
    """Private offline seam; real HA/OS qualification is deliberately absent.

    Declared I/O reservations precede file creation, write and read. Serialization,
    repeated identity hashing and native work are NOT a complete accounting here.
    """
    _require(type(binding) is WorkerReturnBinding and binding.status == 'PREPARED', 'WORKER_RETURN_ALREADY_CONSUMED')
    a = binding._state; a.status = 'ATTEMPTED'
    ledger, identity = a.phase.counter, a.phase.identity
    def attempt(operation, amount=None):
        binding._check()
        return ledger.attempt(operation, identity=identity, sample=sample_provider(), amount=amount)
    def returned(ticket):
        ledger.normal_return(ticket, identity=identity, sample=sample_provider())
        binding._check()
        ledger.validate_return(ticket, identity=identity, sample=sample_provider())
    try:
        binding._check()
        _require(byte_meter is None or (type(byte_meter) is accounting.ArtifactByteMeter
            and byte_meter.counter is ledger and byte_meter.identity is identity),'ROOT_OUTPUT_ORIGINAL_BYTE_METER_REQUIRED')
        if output_budget is not None:
            from .outer_first_return_output_budget import require_origin_output_budget
            require_origin_output_budget(output_budget,a.target,actor='worker')
        codec={} if byte_meter is None else dict(byte_meter=byte_meter)
        a.phase_snapshot = phases._execute_worker_phase_binding(a.phase, backend=backend, sample_provider=sample_provider)
        binding._check(); reply = a.phase_snapshot.reply
        raw = outputs.encode_bound_origin_output(a.target, reply, np=np,**codec)
        binding._check()
        path = a.target.output_root/a.target.artifact_name
        create = attempt('output_create')
        if output_budget is None:
            with path.open('xb') as stream:
                returned(create)
                write = attempt('output_write', len(raw))
                _require(stream.write(raw) == len(raw), 'OUTPUT_INCOMPLETE_WRITE_RETAINED')
                returned(write)
        else:
            require_origin_output_budget(output_budget,a.target,actor='worker')
            write=attempt('output_write',len(raw))
            output_budget.write('origin',raw);returned(write)
            returned(create)
        read = attempt('output_read', len(raw))
        _require(outputs._regular_path(path).st_size == len(raw), 'OUTPUT_READ_SIZE_CHANGED')
        digest=outputs._sha(raw) if byte_meter is None else byte_meter.sha256(raw,label='root_output_digest')
        a.output = outputs.load_bound_origin_output(a.target, expected_artifact_sha256=digest, np=np,
            **codec,**({} if output_budget is None else dict(output_budget=output_budget)))
        _require(a.output.target is a.target and a.output.consumption_snapshot.snapshot_sha256
                 == reply.consumption_snapshot.snapshot_sha256, 'ROOT_OUTPUT_ROUND_TRIP_CHANGED')
        returned(read)
        binding._check(); a.root_physically_returned = True
        returned(a.ticket)
        ledger.finish(identity=identity, sample=sample_provider())
        a.status = 'SEALED_DECLARED_ROOT_OUTPUT'
        return binding.snapshot()
    except Exception as error:
        if isinstance(error, phases.WorkerPhaseStopped): a.phase_snapshot = error.snapshot
        a.status = 'STOPPED'; a.failure = type(error).__name__+':'+str(error)
        if ledger._status == 'OPEN':
            try: ledger._stop(a.failure)
            except counters.CounterReplayStopped: pass
        raise WorkerReturnStopped(str(error), binding.snapshot()) from error


def prepare_worker_admission_request(binding, *, first_return_policy_raw=None,
        expected_first_return_policy_sha256=None, original_packet=None):
    """Export explicit declared pins and real gaps; never accept a grant or run."""
    _require(type(binding) is WorkerReturnBinding, 'EXACT_WORKER_RETURN_BINDING_REQUIRED')
    a = binding._state
    _require(binding.phase_binding is a.phase and binding.output_target is a.target
             and getattr(a.phase.counter, '_worker_return_owner', None) is binding
             and _key(a.phase, a.target, a.ticket) == a.key_json, 'WORKER_RETURN_BINDING_CHANGED')
    outputs._check_target(a.target)
    receipt = binding.snapshot()
    raw = counters._canonical(dict(scope='PENDING_WORKER_ADMISSION_REQUEST_NOT_OWNER_PERMISSION',
        declared_counter_identity=json.loads(counters._identity_bytes(a.phase.identity)),
        declared_integration_receipt_sha256=outputs._sha(receipt.receipt_json),
        declared_integration_status=a.status,
        declared_output_artifact_sha256=None if a.output is None else a.output.artifact_sha256,
        actual_grid_artifact=None, actual_worker_root_return=None, actual_C_g_artifact=None,
        actual_owner_run_decision=None, actual_trusted_global_claim_ledger=None,
        actual_worker_capsule=None, actual_OS_protection_proof=None,
        strict_reference=None, strict_thresholds=None,
        actual_limits=dict.fromkeys(counters.LIMIT_KEYS), new_scientific_run_budget=0,
        missing_artifacts=MISSING_ARTIFACTS, owner_decisions_required=OWNER_DECISIONS,
        actual_worker_root_verified=False, actual_OS_backend_qualified=False,
        **dict.fromkeys(counters.FALSE_FLAGS, False)))
    supplied = (first_return_policy_raw, expected_first_return_policy_sha256, original_packet)
    if any(value is not None for value in supplied):
        _require(all(value is not None for value in supplied),
            'EXPLICIT_FIRST_RETURN_POLICY_PACKET_AND_PIN_REQUIRED')
        from .outer_first_return_policy import annotate_first_return_admission
        return annotate_first_return_admission(raw, a.target.plan,
            policy_raw=first_return_policy_raw, expected_policy_sha256=expected_first_return_policy_sha256,
            original_packet=original_packet)
    return raw
