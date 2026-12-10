"""Reconcile the closed seven-entry observation, never execute or authorize it.

All inputs are caller-supplied, separately pinned bytes. No filesystem/model
imports, wage arithmetic or executable permission branch is provided. Pins and
JSON consistency do not authenticate an Owner or certify source adoption.
"""
from dataclasses import asdict, dataclass, field
import hashlib
import json
from math import isfinite

from .temp31_wage_evidence_preflight import MAX_BYTES, PayloadIdentity, WageInvocationContext

GRANT = 'CH5_O3_OUTER_COMPONENT_SINGLE_PROBE_20261106'
CONTRACT_SHA = '9a5666380e50d3074059276592464236e0f9b1014592b0f0fa15b4724d7e48f4'
WORKER_SHA = 'e516e05284bef83b899ee3a40763ca765b7d82e25b77a6ed67b8496d8c5048cc'
FIXTURE_SHA = '7fa51c0ba111fb57ac5fd204e7877dfd66a63856f3aedd02cad92dea87c1be3a'
MP = 'src/ch5_two_asset_hank/multi_province/'
ROLES = ('contract', 'fixture', 'owner_decision', 'attempt_claim', 'worker_entry',
         'process_output', 'trace', 'worker_result', 'final_receipt')
LABELS = ('temp31_worksite_tax.reconstruct_temp31_worksite_labor',
          'capital_allocation.allocate_productive_capital', 'firm.evaluate_firm',
          'firm.evaluate_firm', 'wage.composite_household_wages',
          'monetary.taylor_assignment', 'fiscal_diagnostics.national_fiscal_diagnostics')
LIMITS = {label: LABELS.count(label) for label in LABELS}
SCOPE = 'SAVED_SEVEN_ENTRY_SYNTHETIC_WAGE_OBSERVATION_ONLY'


def _require(value, code):
    if not value:
        raise ValueError(code)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def _same(a, b):
    return _encode(a) == _encode(b)  # Includes numeric/bool and integer/float distinctions.


def _digest(value):
    return type(value) is str and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def decode_saved_json(raw):
    """Strict data decoding shared with the pending, non-executable binding."""
    _require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, 'SEALED_EVIDENCE_BYTES_REQUIRED')
    def pairs(items):
        result = {}
        for key, value in items:
            _require(key not in result, 'DUPLICATE_EVIDENCE_KEY')
            result[key] = value
        return result
    def number(value):
        result = float(value)
        _require(isfinite(result), 'NONFINITE_EVIDENCE_VALUE')
        return result
    def constant(_value):
        raise ValueError('NONFINITE_EVIDENCE_VALUE')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=pairs,
                      parse_float=number, parse_constant=constant)


@dataclass(frozen=True)
class OuterObservationArtifact:
    role: str
    data: bytes


@dataclass(frozen=True)
class OuterObservationPin:
    role: str
    byte_count: int
    sha256: str


@dataclass(frozen=True, init=False)
class SavedOuterWageObservation:
    context: WageInvocationContext
    inputs: tuple[PayloadIdentity, ...]
    output_bytes: bytes
    evidence_pins: tuple[OuterObservationPin, ...]
    component_manifest: bytes
    trace_sha256: str
    receipt_sha256: str
    scope: str = field(default=SCOPE, init=False)
    recorded_invocation_consistent: bool = field(default=True, init=False)
    live_execution_verified: bool = field(default=False, init=False)
    consumer_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)

    def __init__(self, *_args, **_kwargs):
        raise ValueError('SAVED_OUTER_OBSERVATION_FACTORY_REQUIRED')


def _summary(observation):
    return dict(context=asdict(observation.context), inputs=[asdict(p) for p in observation.inputs],
        output_sha256=_sha(observation.output_bytes), output_bytes=len(observation.output_bytes),
        evidence_pins=[asdict(p) for p in observation.evidence_pins],
        component_manifest_sha256=_sha(observation.component_manifest), trace_sha256=observation.trace_sha256,
        source_attribution='PINNED_WORKER_GUARD_NOT_A_SAVED_FRAME_FILENAME', scope=observation.scope,
        recorded_invocation_consistent=observation.recorded_invocation_consistent,
        live_execution_verified=observation.live_execution_verified, consumer_ready=observation.consumer_ready,
        scientific_acceptance=observation.scientific_acceptance, model_activation=observation.model_activation)


def validate_saved_outer_wage_observation(observation):
    _require(type(observation) is SavedOuterWageObservation, 'EXACT_OUTER_OBSERVATION_REQUIRED')
    _require(type(observation.scope) is str and observation.scope == SCOPE and observation.recorded_invocation_consistent is True
        and all(getattr(observation, key) is False for key in
                ('live_execution_verified', 'consumer_ready', 'scientific_acceptance', 'model_activation')),
        'SAVED_OBSERVATION_CANNOT_GRANT_QUALIFICATION')
    _require(type(observation.context) is WageInvocationContext, 'OBSERVATION_CONTEXT_REQUIRED')
    observation.context.__post_init__()
    _require(type(observation.inputs) is tuple and all(type(p) is PayloadIdentity for p in observation.inputs),
             'OBSERVATION_PAYLOAD_PINS_REQUIRED')
    for pin in observation.inputs:
        pin.__post_init__()
    _require(type(observation.output_bytes) is bytes and type(observation.component_manifest) is bytes,
             'IMMUTABLE_OBSERVATION_BYTES_REQUIRED')
    _require(type(observation.evidence_pins) is tuple
             and all(type(p) is OuterObservationPin for p in observation.evidence_pins)
             and all(type(p.role) is str and p.role in ROLES and _digest(p.sha256)
                     and type(p.byte_count) is int and 0 < p.byte_count <= MAX_BYTES
                     for p in observation.evidence_pins)
             and tuple(p.role for p in observation.evidence_pins) == tuple(sorted(ROLES)),
             'OBSERVATION_EVIDENCE_ROLES_REQUIRED')
    _require(_digest(observation.receipt_sha256)
             and _sha(_encode(_summary(observation))) == observation.receipt_sha256,
             'OBSERVATION_RECEIPT_CHANGED')
    return observation


def reconcile_outer_wage_observation(expected_context, artifacts, expected_pins):
    """A bespoke reader for one closed capture, not a generic permission system.

    Expected pins must come from the caller's trusted saved-evidence inventory.
    The source attribution relies on the pinned worker's profile guard; the
    saved SOURCE_ENTRY event itself does not contain a frame filename.
    """
    _require(type(expected_context) is WageInvocationContext, 'EXPECTED_WAGE_CONTEXT_REQUIRED')
    expected_context.__post_init__()
    _require(type(artifacts) is tuple and len(artifacts) == len(ROLES)
             and all(type(a) is OuterObservationArtifact for a in artifacts)
             and all(type(a.role) is str and a.role in ROLES for a in artifacts)
             and sorted(a.role for a in artifacts) == sorted(ROLES), 'EXACT_OUTER_ARTIFACT_ROLES_REQUIRED')
    _require(type(expected_pins) is tuple and len(expected_pins) == len(ROLES)
             and all(type(p) is OuterObservationPin for p in expected_pins)
             and all(type(p.role) is str and p.role in ROLES for p in expected_pins)
             and sorted(p.role for p in expected_pins) == sorted(ROLES), 'EXACT_OUTER_PIN_ROLES_REQUIRED')
    raw = {a.role: a.data for a in artifacts}
    for pin in expected_pins:
        _require(type(pin.byte_count) is int and 0 < pin.byte_count <= MAX_BYTES and _digest(pin.sha256)
                 and type(raw[pin.role]) is bytes and len(raw[pin.role]) == pin.byte_count
                 and _sha(raw[pin.role]) == pin.sha256, 'OUTER_ARTIFACT_PIN_MISMATCH')
    _require(_sha(raw['contract']) == CONTRACT_SHA and _sha(raw['fixture']) == FIXTURE_SHA,
             'FIXED_CAPTURE_CONTRACT_OR_FIXTURE_CHANGED')
    records = {role: decode_saved_json(data) for role, data in raw.items() if role != 'trace'}
    try:
        return _reconcile(expected_context, raw, records, tuple(sorted(expected_pins, key=lambda p: p.role)))
    except (KeyError, TypeError, IndexError, AttributeError) as error:
        raise ValueError('SAVED_OUTER_RECORD_SHAPE_INVALID') from error


def _reconcile(context, raw, records, pins):
    contract, fixture = records['contract'], records['fixture']
    owner, claim, entry = (records[k] for k in ('owner_decision', 'attempt_claim', 'worker_entry'))
    process, result, final = (records[k] for k in ('process_output', 'worker_result', 'final_receipt'))
    _require(all(v['grant_id'] == GRANT for v in (contract, owner, claim, entry, final)), 'SAVED_GRANT_MISMATCH')
    _require(owner['approved'] is True and type(owner['owner_statement']) is str and owner['owner_statement'].strip()
             and owner['contract_sha256'] == claim['contract_sha256'] == result['contract_sha256']
             == final['contract_sha256'] == CONTRACT_SHA
             and owner['fixture_sha256'] == result['fixture_sha256'] == FIXTURE_SHA
             and owner['worker_sha256'] == WORKER_SHA
             and claim['decision_sha256'] == _sha(raw['owner_decision']), 'SAVED_OWNER_OR_CLAIM_MISMATCH')
    _require(_same(owner['source_call_limits'], LIMITS) and _same(contract['source_call_limits'], LIMITS)
             and _same(owner['max_workers'], 1) and _same(owner['timeout_seconds'], 30)
             and _same(owner['automatic_retries'], 0) and _same(owner['ha_hjb_kfe_calls'], 0)
             and _same(owner['max_windows_ver_queries'], 1)
             and owner['borrows_old_budget'] is False
             and _same(owner['exclusions'], dict(GE=0, initializer=0, matlab=0, o2_factory=0, outer_iteration=0, root=0))
             and _same(claim['attempt_charged'], 1) and _same(claim['automatic_retries'], 0)
             and type(claim['supervisor_pid']) is int and claim['supervisor_pid'] > 0
             and _same(entry['worker_entry'], 1), 'SAVED_BUDGET_OR_ENTRY_MISMATCH')
    _require(_same(process, {'returncode': 0, 'stdout': '', 'stderr': ''})
             and final['status'] == 'CLOSED_CAPTURED_NO_RETRY' and _same(final['attempts_consumed'], 1)
             and _same(final['automatic_retries'], 0) and type(final['wall_seconds']) in (int, float)
             and 0 <= final['wall_seconds'] <= 30
             and all(final[k] is False for k in ('scientific_acceptance', 'model_activation')),
             'SAVED_SUPERVISION_NOT_CLOSED_SUCCESS')
    _require(result['status'] == 'CAPTURED_BOUNDED_SOURCE_COMPONENTS'
             and all(_same(result[k], LIMITS) for k in ('attempted', 'entered', 'returned'))
             and _same(result['HA_HJB_KFE'], 0) and type(result['windows_ver_queries']) is int
             and 0 <= result['windows_ver_queries'] <= 1
             and all(result[k] is False for k in ('consumer_ready', 'scientific_acceptance', 'model_activation')),
             'SAVED_COMPONENT_RESULT_MISMATCH')
    trace = raw['trace']
    _require(_sha(trace) == result['source_call_trace_sha256'], 'SAVED_TRACE_DIGEST_MISMATCH')
    events = [decode_saved_json(line) for line in trace.splitlines()]
    _require(len(events) == 21, 'EXACT_SAVED_TRACE_LENGTH_REQUIRED')
    seen = dict.fromkeys(LIMITS, 0)
    for i, label in enumerate(LABELS):
        attempt, source, returned = events[3*i:3*i+3]
        _require(all(type(e) is dict for e in (attempt, source, returned)), 'SAVED_TRACE_EVENT_SHAPE')
        _require(set(attempt) == {'event', 'label', 'args', 'kwargs'}
                 and set(source) == {'event', 'label', 'count'}
                 and set(returned) == {'event', 'label', 'value'}
                 and [e['event'] for e in (attempt, source, returned)] == ['CALL_ATTEMPT', 'SOURCE_ENTRY', 'SOURCE_RETURN']
                 and all(e['label'] == label for e in (attempt, source, returned)), 'SAVED_TRACE_ORDER_OR_LABEL_MISMATCH')
        seen[label] += 1
        _require(_same(source['count'], seen[label]), 'SAVED_TRACE_ENTRY_COUNT_MISMATCH')
    wage_args, wage_values = events[12]['args'], events[14]['value']
    _require(type(wage_args) is list and len(wage_args) == 4 and type(wage_values) is list
             and len(wage_values) == len(fixture['states'])
             and all(type(v) in (int, float) and isfinite(v) and v > 0 for v in wage_values),
             'SAVED_WAGE_SHAPE_OR_VALUE_MISMATCH')
    states = fixture['states']
    firm_wages = [events[k]['value']['wjt'] for k in (8, 11)]
    preferences = {key: fixture['params'][key] for key in ('phi_l', 'alphal')}
    _require(_same(wage_args, [states, firm_wages, fixture['phi'], fixture['sigma']])
             and _same(events[12]['kwargs'], preferences), 'SAVED_WAGE_ARGUMENT_LINEAGE_MISMATCH')
    observation = result['observation']
    _require(_same([s['w'] for s in observation['candidate_state']], wage_values)
             and observation['scope'] == 'BOUNDED_SOURCE_COMPONENT_OBSERVATION_NOT_HA_OR_GE_ACCEPTANCE'
             and all(observation[k] is False for k in ('consumer_ready', 'scientific_acceptance', 'model_activation', 'real_data_accepted'))
             and _same(observation['HA_HJB_KFE'], 0)
             and observation['o2_factory_runtime'] == 'NOT_RUN_SUPPLIED_FIELD_VIEW_ONLY', 'SAVED_CANDIDATE_SCOPE_MISMATCH')
    component_pins = {path: pin for path, pin in contract['artifacts'].items() if path.startswith(MP)}
    _require(len(component_pins) == 14 and _sha(_encode(component_pins)) == fixture['source_bundle_identity'],
             'SAVED_COMPONENT_MANIFEST_MISMATCH')
    snapshot = _encode(states)
    derived_context = WageInvocationContext(GRANT, tuple(s['name'] for s in states), 1, 2, _sha(snapshot),
        fixture['source_bundle_identity'], fixture['source_root_metadata_identity'])
    _require(derived_context == context
             and _sha(contract['authorized_source_root'].encode()) == context.source_root_sha256,
             'SAVED_WAGE_CONTEXT_MISMATCH')
    payloads = dict(generation_snapshot=snapshot, gross_firm_wages=_encode(firm_wages),
        destination_taxes=_encode([s['tau'] for s in states]), phi_destination_origin=_encode(fixture['phi']),
        sigma_destination_origin=_encode(fixture['sigma']), preferences=_encode(preferences))
    values = dict(context=context, inputs=tuple(PayloadIdentity(role, _sha(data), len(data)) for role, data in sorted(payloads.items())),
        output_bytes=_encode(wage_values), evidence_pins=pins, component_manifest=_encode(component_pins),
        trace_sha256=_sha(trace), scope=SCOPE, recorded_invocation_consistent=True, live_execution_verified=False,
        consumer_ready=False, scientific_acceptance=False, model_activation=False)
    receipt = object.__new__(SavedOuterWageObservation)
    for key, value in values.items():
        object.__setattr__(receipt, key, value)
    object.__setattr__(receipt, 'receipt_sha256', _sha(_encode(_summary(receipt))))
    return validate_saved_outer_wage_observation(receipt)
