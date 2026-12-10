"""Bounded source-byte checks and pending wage payload identities only.

No scientific module, producer or solver is imported or called. Matching source
pins proves byte identity against the caller's authority, not source adoption.
Payload matching does not witness a producer invocation or validate economics.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
import math
import os
from pathlib import Path
import stat

SOURCE_ROLE_PATHS = (
    ('wage_producer', 'src/ch5_two_asset_hank/multi_province/wage.py'),
    ('net_wage_contract', 'src/ch5_two_asset_hank/multi_province/temp31_ha_taxfree_bootstrap.py'),
    ('initializer', 'src/ch5_two_asset_hank/multi_province/temp31_asset_return_initializer.py'),
    ('hjb', 'src/ch5_two_asset_hank/temp31_netwage_hjb.py'),
    ('policy', 'src/ch5_two_asset_hank/temp31_netwage_policy.py'),
    ('economics', 'src/ch5_two_asset_hank/temp31_netwage_economics.py'),
    ('kfe', 'src/ch5_two_asset_hank/matlab_faithful_kfe.py'),
    ('aggregation', 'exports/matlab_faithful_two_asset_ha.py'),
    ('grid_reference', 'validators/multi_province/mp4c_python_annual_production.py'),
)
WAGE_INPUT_ROLES = ('gross_firm_wages', 'destination_taxes', 'phi_destination_origin',
                    'sigma_destination_origin', 'preferences', 'generation_snapshot')
MAX_BYTES = 1024 * 1024


class PreflightBlocked(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise PreflightBlocked(code)


def _text(value: object) -> bool:
    return type(value) is str and bool(value.strip())


def _digest(value: object, size: int = 64) -> None:
    _require(type(value) is str and len(value) == size
             and all(c in '0123456789abcdef' for c in value), 'INVALID_DIGEST_IDENTITY')


def _sealed_bytes(data: object) -> None:
    _require(type(data) is bytes and 0 < len(data) <= MAX_BYTES, 'SEALED_BYTES_REQUIRED')


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class SourcePin:
    role: str
    git_blob: str
    sha256: str
    byte_count: int

    def __post_init__(self) -> None:
        _require(_text(self.role) and self.role in dict(SOURCE_ROLE_PATHS), 'UNKNOWN_SOURCE_ROLE')
        _digest(self.git_blob, 40)
        _digest(self.sha256)
        _require(type(self.byte_count) is int and 0 < self.byte_count <= MAX_BYTES,
                 'INVALID_SOURCE_SIZE')


@dataclass(frozen=True, init=False)
class SourceBundleReceipt:
    """Created only by the source-reading API, not by deserialized claims."""
    files: tuple[SourcePin, ...]
    root_sha256: str
    bundle_sha256: str
    scope: str
    model_activation: bool

    def __init__(self, *_args: object, **_kwargs: object):
        raise PreflightBlocked('SOURCE_RECEIPT_FACTORY_REQUIRED')


def _path_chain(path: Path) -> dict[Path, os.stat_result]:
    result = {}
    for ancestor in (*reversed(path.parents), path):
        info = os.lstat(ancestor)
        _require(not stat.S_ISLNK(info.st_mode)
                 and not getattr(info, 'st_file_attributes', 0) & 0x400,
                 'REPARSE_OR_SYMLINK_PATH')
        result[ancestor] = info
    return result


def _stamp(info: os.stat_result) -> tuple[int, ...]:
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def _same_open_file(before: os.stat_result, opened: os.stat_result) -> bool:
    # Some Windows descriptor stat fields may be unavailable/zero.
    return (before.st_size == opened.st_size and before.st_mtime_ns == opened.st_mtime_ns
            and (not before.st_ino or not opened.st_ino or before.st_ino == opened.st_ino)
            and (not before.st_dev or not opened.st_dev or before.st_dev == opened.st_dev))


def verify_source_bundle(source_root: str, pins: tuple[SourcePin, ...]) -> SourceBundleReceipt:
    """Read only nine fixed code paths, using caller-approved expected pins.

    Ancestors are checked before and after bounded reads. This is not an atomic
    OS isolation mechanism or a rebind of any historical protection baseline.
    """
    _require(_text(source_root) and os.path.isabs(source_root), 'ABSOLUTE_SOURCE_ROOT_REQUIRED')
    roles = {role for role, _ in SOURCE_ROLE_PATHS}
    _require(type(pins) is tuple and len(pins) == len(roles)
             and all(type(pin) is SourcePin for pin in pins)
             and {pin.role for pin in pins} == roles, 'SOURCE_ROLES_MISMATCH')
    root = Path(os.path.abspath(source_root))
    try:
        chain = _path_chain(root)
        _require(stat.S_ISDIR(chain[root].st_mode), 'SOURCE_ROOT_NOT_DIRECTORY')
        checked = []
        for pin in sorted(pins, key=lambda p: p.role):
            path = root / dict(SOURCE_ROLE_PATHS)[pin.role]
            before = _path_chain(path)
            info = before[path]
            _require(stat.S_ISREG(info.st_mode), 'SOURCE_NOT_REGULAR_FILE')
            _require(info.st_size == pin.byte_count, 'SOURCE_SIZE_MISMATCH')
            with open(path, 'rb') as stream:
                _require(_same_open_file(info, os.fstat(stream.fileno())), 'SOURCE_CHANGED_DURING_READ')
                raw = stream.read(pin.byte_count + 1)
                _require(_same_open_file(info, os.fstat(stream.fileno())), 'SOURCE_CHANGED_DURING_READ')
            after = _path_chain(path)
            _require(before.keys() == after.keys()
                     and all(_stamp(before[p]) == _stamp(after[p]) for p in before),
                     'SOURCE_CHANGED_DURING_READ')
            blob = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
            _require(len(raw) == pin.byte_count and _sha(raw) == pin.sha256
                     and blob == pin.git_blob, 'SOURCE_DIGEST_MISMATCH')
            checked.append(pin)
    except OSError as error:
        raise PreflightBlocked('SOURCE_PATH_UNAVAILABLE') from error
    root_id = _sha(os.path.normcase(str(root)).encode('utf-8'))
    body = {'root_sha256': root_id, 'files': [
        [p.role, dict(SOURCE_ROLE_PATHS)[p.role], p.git_blob, p.sha256, p.byte_count] for p in checked]}
    bundle_id = _sha(json.dumps(body, sort_keys=True, separators=(',', ':')).encode('utf-8'))
    receipt = object.__new__(SourceBundleReceipt)
    for name, value in (('files', tuple(checked)), ('root_sha256', root_id),
                        ('bundle_sha256', bundle_id), ('scope', 'SOURCE_BYTES_VERIFIED_ONLY'),
                        ('model_activation', False)):
        object.__setattr__(receipt, name, value)
    return receipt


@dataclass(frozen=True)
class WageInvocationContext:
    context_id: str
    province_order: tuple[str, ...]
    generated_after_iteration: int
    entering_iteration: int
    input_snapshot_sha256: str
    source_bundle_sha256: str
    source_root_sha256: str

    def __post_init__(self) -> None:
        _require(_text(self.context_id), 'INVALID_CONTEXT_ID')
        order = self.province_order
        _require(type(order) is tuple and len(order) >= 2 and all(_text(x) for x in order)
                 and len(set(order)) == len(order), 'INVALID_PROVINCE_ORDER')
        _require(type(self.generated_after_iteration) is int and self.generated_after_iteration >= 1
                 and type(self.entering_iteration) is int and self.entering_iteration >= 1,
                 'INVALID_ITERATION')
        _require(self.entering_iteration == self.generated_after_iteration + 1,
                 'ITERATION_HANDOFF_MISMATCH')
        for digest in (self.input_snapshot_sha256, self.source_bundle_sha256, self.source_root_sha256):
            _digest(digest)


@dataclass(frozen=True)
class WageInputPayload:
    role: str
    data: bytes

    def __post_init__(self) -> None:
        _require(_text(self.role) and self.role in WAGE_INPUT_ROLES, 'UNKNOWN_INPUT_ROLE')
        _sealed_bytes(self.data)


@dataclass(frozen=True)
class PayloadIdentity:
    role: str
    sha256: str
    byte_count: int

    def __post_init__(self) -> None:
        _require(_text(self.role) and self.role in WAGE_INPUT_ROLES, 'UNKNOWN_INPUT_ROLE')
        _digest(self.sha256)
        _require(type(self.byte_count) is int and 0 < self.byte_count <= MAX_BYTES,
                 'SEALED_BYTES_REQUIRED')


@dataclass(frozen=True)
class PendingWageEnvelope:
    context: WageInvocationContext
    source_bundle_sha256: str
    inputs: tuple[PayloadIdentity, ...]
    output_sha256: str
    output_byte_count: int
    scope: str = field(default='PENDING_INVOCATION_NOT_EXECUTION_VERIFIED', init=False)
    producer_invocation_verified: bool = field(default=False, init=False)
    consumer_ready: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        _require(type(self.context) is WageInvocationContext, 'INVALID_INVOCATION_CONTEXT')
        _digest(self.source_bundle_sha256)
        _require(self.source_bundle_sha256 == self.context.source_bundle_sha256,
                 'SOURCE_RECEIPT_MISMATCH')
        _require(type(self.inputs) is tuple and len(self.inputs) == len(WAGE_INPUT_ROLES)
                 and all(type(p) is PayloadIdentity for p in self.inputs)
                 and tuple(p.role for p in self.inputs) == tuple(sorted(WAGE_INPUT_ROLES)),
                 'INPUT_ROLES_MISMATCH')
        _digest(self.output_sha256)
        _require(type(self.output_byte_count) is int and 0 < self.output_byte_count <= MAX_BYTES,
                 'SEALED_BYTES_REQUIRED')


@dataclass(frozen=True)
class PendingPayloadMatch:
    identities_match: bool = field(default=True, init=False)
    consumer_ready: bool = field(default=False, init=False)
    scope: str = field(default='PAYLOAD_IDENTITY_MATCH_ONLY', init=False)


def capture_pending_wage_envelope(
    context: WageInvocationContext,
    sources: SourceBundleReceipt,
    inputs: tuple[WageInputPayload, ...],
    net_wage_output: bytes,
) -> PendingWageEnvelope:
    """Seal caller-supplied bytes, without decoding/repricing or running wage.py."""
    _require(type(context) is WageInvocationContext, 'INVALID_INVOCATION_CONTEXT')
    _require(type(sources) is SourceBundleReceipt
             and context.source_bundle_sha256 == sources.bundle_sha256
             and context.source_root_sha256 == sources.root_sha256, 'SOURCE_RECEIPT_MISMATCH')
    _require(type(inputs) is tuple and len(inputs) == len(WAGE_INPUT_ROLES)
             and all(type(p) is WageInputPayload for p in inputs)
             and {p.role for p in inputs} == set(WAGE_INPUT_ROLES), 'INPUT_ROLES_MISMATCH')
    snapshot = next(p.data for p in inputs if p.role == 'generation_snapshot')
    _require(_sha(snapshot) == context.input_snapshot_sha256, 'SNAPSHOT_PAYLOAD_MISMATCH')
    _sealed_bytes(net_wage_output)
    pins = tuple(PayloadIdentity(p.role, _sha(p.data), len(p.data))
                 for p in sorted(inputs, key=lambda p: p.role))
    return PendingWageEnvelope(context, sources.bundle_sha256, pins,
                               _sha(net_wage_output), len(net_wage_output))


def check_pending_payloads(
    envelope: PendingWageEnvelope,
    context: WageInvocationContext,
    sources: SourceBundleReceipt,
    inputs: tuple[WageInputPayload, ...],
    net_wage_output: bytes,
) -> PendingPayloadMatch:
    _require(type(context) is WageInvocationContext, 'INVALID_INVOCATION_CONTEXT')
    _require(type(envelope) is PendingWageEnvelope and envelope.context == context,
             'INVOCATION_CONTEXT_MISMATCH')
    expected = capture_pending_wage_envelope(context, sources, inputs, net_wage_output)
    _require(envelope.inputs == expected.inputs, 'INPUT_PAYLOAD_MISMATCH')
    _require(envelope.output_sha256 == expected.output_sha256
             and envelope.output_byte_count == expected.output_byte_count, 'OUTPUT_PAYLOAD_MISMATCH')
    _require(envelope.source_bundle_sha256 == expected.source_bundle_sha256, 'SOURCE_RECEIPT_MISMATCH')
    return PendingPayloadMatch()


def require_scientific_consumer_ready(envelope: PendingWageEnvelope, **_ignored_flags: object) -> None:
    _require(type(envelope) is PendingWageEnvelope, 'INVALID_PENDING_ENVELOPE')
    raise PreflightBlocked('PRODUCER_INVOCATION_NOT_VERIFIED')


SAVED_WITNESS_ROLES = ('authorization', 'fixture', 'entry_claim', 'supervisor',
                       'actual_input', 'entry', 'return', 'lineage', 'result', 'ledger')


@dataclass(frozen=True)
class SavedWitnessArtifact:
    role: str
    data: bytes

    def __post_init__(self) -> None:
        _require(_text(self.role) and self.role in SAVED_WITNESS_ROLES, 'UNKNOWN_SAVED_ARTIFACT_ROLE')
        _sealed_bytes(self.data)


@dataclass(frozen=True)
class SavedWitnessPin:
    role: str
    sha256: str
    byte_count: int

    def __post_init__(self) -> None:
        _require(_text(self.role) and self.role in SAVED_WITNESS_ROLES, 'UNKNOWN_SAVED_ARTIFACT_ROLE')
        _digest(self.sha256)
        _require(type(self.byte_count) is int and 0 < self.byte_count <= MAX_BYTES,
                 'SAVED_ARTIFACT_SIZE_INVALID')


@dataclass(frozen=True, init=False)
class SavedWageWitness:
    """Pinned saved records agree; this is neither a live witness nor a credential."""
    pending: PendingWageEnvelope
    witness_bundle_sha256: str
    recorded_invocation_consistent: bool
    live_execution_verified: bool
    consumer_ready: bool
    model_activation: bool
    scope: str

    def __init__(self, *_args: object, **_kwargs: object):
        raise PreflightBlocked('SAVED_WITNESS_FACTORY_REQUIRED')


def _canonical_record(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def _saved_json(raw: bytes) -> dict:
    def pairs(items):
        result = {}
        for key, value in items:
            _require(key not in result, 'SAVED_JSON_INVALID')
            result[key] = value
        return result

    def constant(_value):
        raise PreflightBlocked('SAVED_JSON_INVALID')

    try:
        result = json.loads(raw.decode('utf-8'), object_pairs_hook=pairs, parse_constant=constant)
        _require(type(result) is dict, 'SAVED_JSON_INVALID')
        _canonical_record(result)  # Also rejects overflowed JSON exponents.
        return result
    except (ValueError, UnicodeError, RecursionError) as error:
        raise PreflightBlocked('SAVED_JSON_INVALID') from error


def reconcile_saved_wage_witness(
    context: WageInvocationContext,
    sources: SourceBundleReceipt,
    artifacts: tuple[SavedWitnessArtifact, ...],
    expected_pins: tuple[SavedWitnessPin, ...],
) -> SavedWageWitness:
    """Reconcile one successful synthetic observation without re-running it.

    Expected artifact pins must come from a separately authorized, fixed saved
    evidence manifest. Caller-supplied hashes alone do not authenticate execution.
    This function performs no filesystem reads, source imports or wage arithmetic;
    it preserves the old pending/consumer gate and does not adopt scientific data.
    """
    _require(type(context) is WageInvocationContext, 'INVALID_INVOCATION_CONTEXT')
    _require(type(sources) is SourceBundleReceipt
             and context.source_bundle_sha256 == sources.bundle_sha256
             and context.source_root_sha256 == sources.root_sha256, 'SOURCE_RECEIPT_MISMATCH')
    for values, cls in ((artifacts, SavedWitnessArtifact), (expected_pins, SavedWitnessPin)):
        _require(type(values) is tuple and len(values) == len(SAVED_WITNESS_ROLES)
                 and all(type(v) is cls for v in values)
                 and {v.role for v in values} == set(SAVED_WITNESS_ROLES), 'SAVED_ARTIFACT_ROLES_MISMATCH')
    raw = {v.role: v.data for v in artifacts}
    for pin in expected_pins:
        _require(len(raw[pin.role]) == pin.byte_count and _sha(raw[pin.role]) == pin.sha256,
                 'SAVED_ARTIFACT_PIN_MISMATCH')
    records = {role: _saved_json(data) for role, data in raw.items() if role != 'ledger'}
    ledger = [_saved_json(line) for line in raw['ledger'].splitlines()]
    try:
        pending = _reconcile_saved_records(context, sources, raw, records, ledger)
    except PreflightBlocked:
        raise
    except (KeyError, TypeError, ValueError, IndexError, RecursionError) as error:
        raise PreflightBlocked('SAVED_RECORD_SHAPE_INVALID') from error
    receipt = object.__new__(SavedWageWitness)
    bundle = _sha(_canonical_record([asdict(p) for p in sorted(expected_pins, key=lambda p: p.role)]))
    for name, value in (('pending', pending), ('witness_bundle_sha256', bundle),
                        ('recorded_invocation_consistent', True), ('live_execution_verified', False),
                        ('consumer_ready', False), ('model_activation', False),
                        ('scope', 'SAVED_SYNTHETIC_WAGE_OBSERVATION_RECONCILED_ONLY')):
        object.__setattr__(receipt, name, value)
    return receipt


def _reconcile_saved_records(context, sources, raw, records, ledger):
    auth, fixture, claim = (records[r] for r in ('authorization', 'fixture', 'entry_claim'))
    supervisor, actual, entry, returned, lineage, result = (
        records[r] for r in ('supervisor', 'actual_input', 'entry', 'return', 'lineage', 'result'))
    same = lambda a, b: _canonical_record(a) == _canonical_record(b)
    wage = next(p for p in sources.files if p.role == 'wage_producer')
    fixture_sha = _sha(raw['fixture'])
    _require(same(auth['maximum_workers'], 3) and same(auth['timeout_seconds'], 30)
             and same(auth['total_producer_entries_limit'], 1)
             and same(auth['initializer_root_HA_HJB_KFE_GE_IRF_policy_MATLAB_limit'], 0)
             and auth['fixture_sha256'] == fixture_sha
             and same(auth['fixture_bytes'], len(raw['fixture'])), 'SAVED_AUTHORIZATION_MISMATCH')
    _require(claim['attempt'] == 'attempt01' and same(claim['entry_number'], 1)
             and claim['authorization_sha256'] == _sha(raw['authorization'])
             and claim['fixture_sha256'] == fixture_sha and claim['source_blob'] == wage.git_blob,
             'SAVED_CLAIM_MISMATCH')
    _require(same(supervisor['worker_number'], 1) and same(supervisor['timeout_seconds'], 30)
             and supervisor['timeout'] is False and same(supervisor['exit_code'], 0)
             and type(supervisor['wall_seconds']) in (int, float)
             and math.isfinite(supervisor['wall_seconds']) and 0 <= supervisor['wall_seconds'] <= 30
             and supervisor['entry_claim_exists'] is True and supervisor['result_exists'] is True,
             'SAVED_SUPERVISOR_MISMATCH')
    counts = {'producer_entries': 1, 'producer_bodies_admitted': 1, 'producer_returns': 1,
              'prohibited_source_attempts': 0, 'prohibited_source_bodies': 0}
    _require(same(result['counts'], counts), 'SAVED_CALL_COUNTS_MISMATCH')
    status = 'PASS_SINGLE_SOURCE_WAGE_OBSERVATION_ON_SYNTHETIC_INPUTS'
    kinds = ['producer_definitions_imported', 'producer_entry_claimed', 'producer_return_observed', 'finished']
    _require(len(ledger) == 4 and [item.get('kind') for item in ledger] == kinds, 'SAVED_LEDGER_MISMATCH')
    _require(same(ledger[0]['body_calls'], 0) and same(ledger[1]['number'], 1)
             and same(ledger[2]['number'], 1) and same(ledger[3]['counts'], counts)
             and ledger[3]['status'] == status, 'SAVED_LEDGER_MISMATCH')
    times = [item['elapsed'] for item in ledger]
    _require(all(type(t) in (int, float) and math.isfinite(t) and 0 <= t <= supervisor['wall_seconds']
                 for t in times) and times == sorted(times), 'SAVED_LEDGER_MISMATCH')
    _require(all(result[key] is False for key in ('scientific_acceptance', 'consumer_released', 'pending_consumer_ready')),
             'SAVED_SCIENTIFIC_RELEASE_FORBIDDEN')
    _require(result['status'] == status and result['consumer_gate'] == 'PRODUCER_INVOCATION_NOT_VERIFIED'
             and result['loaded_scipy_or_original_packages'] == []
             and all(result[key] is True for key in ('no_more_workers_after_entry', 'entry_claim_exists',
                                                    'actual_input_identity_match', 'actual_output_identity_match'))
             and same(result['source_files_verified'], 9), 'SAVED_RESULT_MISMATCH')
    _require(same(lineage['source_receipt'], asdict(sources))
             and same(fixture['source_role_pin'], asdict(wage))
             and result['source_blob'] == wage.git_blob and result['source_sha256'] == wage.sha256,
             'SAVED_SOURCE_RECEIPT_MISMATCH')
    _require(fixture['source_function'] == 'composite_household_wages'
             and entry['code_filename_matches'] is True
             and type(entry['code_first_line']) is int and entry['code_first_line'] > 0,
             'SAVED_ENTRY_SOURCE_MISMATCH')
    _require(fixture['context_id'] == context.context_id
             and same(fixture['province_order'], context.province_order)
             and same(fixture['generated_after_iteration'], context.generated_after_iteration)
             and same(fixture['entering_iteration'], context.entering_iteration)
             and context.generated_after_iteration == 1 and context.entering_iteration == 2,
             'SAVED_CONTEXT_MISMATCH')
    args = entry['arguments']
    argument_sha = _sha(_canonical_record(args))
    _require(same(args, actual['arguments']) and argument_sha == entry['canonical_sha256']
             and argument_sha == actual['canonical_sha256'] == lineage['observed_input_sha256']
             and actual['fixture_sha256'] == result['input_fixture_sha256'] == fixture_sha
             and lineage['arguments_from_actual_frame'] is True, 'SAVED_ARGUMENT_IDENTITY_MISMATCH')
    _require(same(args['provinces'], fixture['provinces'])
             and same([p['name'] for p in args['provinces']], context.province_order)
             and all(same(args[k], fixture[f]) for k, f in (
                 ('phi_mat', 'phi_destination_origin'), ('sigmau_mat', 'sigma_destination_origin'),
                 ('phi_l', 'phi_l'), ('alphal', 'alphal'))), 'SAVED_ARGUMENT_IDENTITY_MISMATCH')
    values = returned['values']
    output = _canonical_record(values)
    _require(type(values) is list and len(values) == len(context.province_order)
             and all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in values)
             and same(values, result['output']) and returned['element_types'] == ['numpy.float64'] * len(values)
             and _sha(output) == returned['canonical_sha256'] == result['observed_output_sha256']
             == lineage['observed_output_sha256'] and lineage['output_from_actual_return'] is True,
             'SAVED_RETURN_IDENTITY_MISMATCH')
    snapshot = {'classification': 'ISOLATED_SYNTHETIC_PRODUCER_INPUT_SNAPSHOT_NOT_OUTER_STATE',
                'context_id': context.context_id, 'generated_after_iteration': 1, 'arguments': args}
    payloads = tuple(WageInputPayload(role, _canonical_record(value)) for role, value in (
        ('generation_snapshot', snapshot), ('gross_firm_wages', args['firm_wages']),
        ('destination_taxes', [p['tau'] for p in args['provinces']]), ('phi_destination_origin', args['phi_mat']),
        ('sigma_destination_origin', args['sigmau_mat']), ('preferences', {'phi_l': args['phi_l'], 'alphal': args['alphal']})))
    pending = capture_pending_wage_envelope(context, sources, payloads, output)
    _require(same(lineage['pending_envelope'], asdict(pending))
             and same(lineage['payload_match'], asdict(PendingPayloadMatch()))
             and lineage['consumer_gate'] == 'PRODUCER_INVOCATION_NOT_VERIFIED'
             and lineage['scope'] == 'ONE_REAL_SOURCE_FUNCTION_CALL_ON_SYNTHETIC_INPUTS_NOT_PRODUCTION_OR_ACCEPTANCE',
             'SAVED_PENDING_ENVELOPE_MISMATCH')
    return pending
