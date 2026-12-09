"""Inert admission of opaque declarations, never scientific credentials.

No filesystem, scientific arrays, model imports, callbacks or numerical diagnostics. All
authority/source/runtime references supplied here remain unverified declarations.
Even internally complete records cannot enable a scientific consumer or solver.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
import hashlib
import json

WAGE_INPUT_ROLES = ('gross_firm_wages', 'destination_taxes', 'phi_destination_origin',
                    'sigma_destination_origin', 'preferences', 'generation_snapshot')
COMPONENT_ROLES = ('hjb', 'post_operator', 'kfe', 'aggregate')
DENSITY_ROLES = ('raw_vector', 'normalized_vector', 'density', 'normalization_factor')
DENSITY_DIAGNOSTIC_ROLES = ('finite', 'minimum', 'mass', 'negative_mass')
UNSCALED_STATS = 'HOUSEHOLD_STATS_UNSCALED_BY_POPULATION'
SOURCE_WEIGHT = 'DB_DA_DISCRETE_Z'
REASON_CODES = (
    'WAGE_SCOPE_NOT_PRODUCTION', 'UNVERIFIED_SOURCE_OR_INPUT_SCOPE', 'WAGE_ENTRY_UNKNOWN',
    'WAGE_INPUT_RETURN_LINEAGE_MISMATCH', 'WAGE_NONPOSITIVE_FOR_CURRENT_CONSUMER',
    'LEGACY_SYNTHETIC_ADAPTER_FORBIDDEN', 'WAGE_CONTEXT_ITERATION_MISMATCH', 'GRID_IDENTITY_CHANGED',
    'HJB_NOT_CONVERGED', 'OPERATOR_LINEAGE_UNVERIFIED',
    'CONTAMINATED_RESIDUAL_NOT_ORIGINAL_STATIONARITY', 'SCIENTIFIC_CRITERIA_NOT_BOUND',
    'BATCH_INCOMPLETE_OR_ORDER_MISMATCH', 'REAL_EXECUTION_DISABLED',
)


class AdmissionBlocked(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _require(condition, code):
    if not condition:
        raise AdmissionBlocked(code)


def _text(value):
    return (type(value) is str and bool(value.strip())
            and not any(0xD800 <= ord(c) <= 0xDFFF for c in value))


def _enum(value, choices, code):
    _require(type(value) is str and value in choices, code)


@dataclass(frozen=True)
class EvidenceIdentity:
    """An opaque byte identity claim; this class never reads or verifies bytes."""
    sha256: str
    byte_count: int
    encoding: str
    source_ref: str

    def __post_init__(self):
        _require(type(self.sha256) is str and len(self.sha256) == 64
                 and all(c in '0123456789abcdef' for c in self.sha256)
                 and type(self.byte_count) is int and self.byte_count > 0
                 and _text(self.encoding) and _text(self.source_ref), 'INVALID_EVIDENCE_IDENTITY')


def _identity(value, *, optional=False):
    _require((optional and value is None) or type(value) is EvidenceIdentity, 'INVALID_EVIDENCE_IDENTITY')


def _role_ids(values, roles):
    _require(type(values) is tuple, 'INVALID_ROLE_IDENTITIES')
    seen = set()
    for row in values:
        _require(type(row) is tuple and len(row) == 2 and _text(row[0])
                 and row[0] in roles and row[0] not in seen, 'INVALID_ROLE_IDENTITIES')
        _identity(row[1])
        seen.add(row[0])


def _metadata_id(value):
    raw = json.dumps(asdict(value), sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    return EvidenceIdentity(hashlib.sha256(raw).hexdigest(), len(raw),
                            'CANONICAL_JSON_UTF8', 'INERT_ENGINEERING_METADATA_ONLY')


def _codes(values):
    return tuple(code for code in REASON_CODES if code in values)


def _report(cls, **values):
    # Only internal factories produce reports. This is an API invariant, not an
    # isolation boundary against arbitrary hostile code in the same interpreter.
    result = object.__new__(cls)
    for name, descriptor in cls.__dataclass_fields__.items():
        object.__setattr__(result, name, values[name] if name in values else descriptor.default)
    return result


@dataclass(frozen=True)
class WageContext:
    context_id: str
    province_order: tuple[str, ...]
    generated_after_iteration: int | None
    entering_iteration: int
    generation_snapshot_id: EvidenceIdentity
    source_bundle_id: EvidenceIdentity
    input_authority_ref: str | None
    run_authority_ref: str | None
    data_scope: str
    tax_treatment: str = 'NET_ONCE'

    def __post_init__(self):
        _require(_text(self.context_id), 'INVALID_CONTEXT')
        p = self.province_order
        _require(type(p) is tuple and len(p) >= 2 and all(_text(x) for x in p)
                 and len(set(p)) == len(p), 'INVALID_PROVINCE_ORDER')
        _require(type(self.entering_iteration) is int and self.entering_iteration >= 1,
                 'WAGE_CONTEXT_ITERATION_MISMATCH')
        generated = self.generated_after_iteration
        _require((generated is None and self.entering_iteration == 1)
                 or (type(generated) is int and generated >= 1 and self.entering_iteration == generated + 1),
                 'WAGE_CONTEXT_ITERATION_MISMATCH')
        _identity(self.generation_snapshot_id); _identity(self.source_bundle_id)
        _require(all(x is None or _text(x) for x in (self.input_authority_ref, self.run_authority_ref)), 'INVALID_AUTHORITY_REFERENCE')
        _enum(self.data_scope, ('NUMERICAL_GUESS', 'FIXED_SYNTHETIC', 'FORMAL_INPUTS_BOUND', 'UNVERIFIED'), 'INVALID_DATA_SCOPE')
        _require(type(self.tax_treatment) is str and self.tax_treatment == 'NET_ONCE', 'NET_WAGE_REQUIRED')


@dataclass(frozen=True)
class ProductionWageCandidate:
    """May declare a live candidate; it can never represent verified live execution."""
    context: WageContext
    kind: str
    output_shape: tuple[int, ...] | None
    actual_arguments_id: EvidenceIdentity | None = None
    payload_arguments_id: EvidenceIdentity | None = None
    actual_return_id: EvidenceIdentity | None = None
    payload_output_id: EvidenceIdentity | None = None
    six_input_roles: tuple[tuple[str, EvidenceIdentity], ...] = ()
    invocation_claim_ref: EvidenceIdentity | None = None
    runtime_source_identity: EvidenceIdentity | None = None
    event_lineage_ref: EvidenceIdentity | None = None
    saved_manifest_ref: EvidenceIdentity | None = None
    execution_outcome: str = 'NOT_CALLED'
    output_domain_claim: str = 'UNVERIFIED'
    consumer_path: str = 'UNBOUND'
    scope: str = field(default='INERT_UNVERIFIED_CANDIDATE_DECLARATION', init=False)
    live_execution_verified: bool = field(default=False, init=False)

    def __post_init__(self):
        _require(type(self.context) is WageContext, 'INVALID_CONTEXT')
        _enum(self.kind, ('NUMERICAL_BOOTSTRAP19', 'SAVED_SYNTHETIC_OBSERVATION', 'LIVE_SOURCE_OBSERVATION_CANDIDATE'), 'INVALID_WAGE_KIND')
        _require((self.output_shape is None and self.kind != 'NUMERICAL_BOOTSTRAP19')
                 or (type(self.output_shape) is tuple and len(self.output_shape) == 1
                     and type(self.output_shape[0]) is int and self.output_shape[0] > 0), 'INVALID_OUTPUT_SHAPE')
        for name in ('actual_arguments_id', 'payload_arguments_id', 'actual_return_id', 'payload_output_id',
                     'invocation_claim_ref', 'runtime_source_identity', 'event_lineage_ref', 'saved_manifest_ref'):
            _identity(getattr(self, name), optional=True)
        _role_ids(self.six_input_roles, WAGE_INPUT_ROLES)
        _enum(self.execution_outcome, ('NOT_CALLED', 'RECORDED_ONLY', 'RETURN_OBSERVED', 'FAILED', 'UNKNOWN'), 'INVALID_EXECUTION_OUTCOME')
        _enum(self.output_domain_claim, ('UNVERIFIED', 'POSITIVE', 'NONPOSITIVE'), 'INVALID_DOMAIN_CLAIM')
        _enum(self.consumer_path, ('UNBOUND', 'LEGACY_SYNTHETIC_RECOMPUTATION'), 'INVALID_CONSUMER_PATH')


@dataclass(frozen=True, init=False)
class WageAdmissionReport:
    candidate_id: EvidenceIdentity
    context: WageContext
    classification: str
    missing_requirements: tuple[str, ...]
    block_codes: tuple[str, ...]
    consumer_ready: bool = False
    real_execution_enabled: bool = False
    scientific_acceptance: bool = False

    def __init__(self, *_args, **_kwargs):
        raise AdmissionBlocked('REPORT_FACTORY_REQUIRED')


def inspect_wage_candidate(candidate: ProductionWageCandidate) -> WageAdmissionReport:
    _require(type(candidate) is ProductionWageCandidate, 'INVALID_WAGE_CANDIDATE')
    c, ctx = candidate, candidate.context
    reasons = ['UNVERIFIED_SOURCE_OR_INPUT_SCOPE', 'REAL_EXECUTION_DISABLED']
    missing = ['independent source/input adoption', 'verified runtime witness', 'compatible scientific consumer bridge',
               'actual positive consumer wage domain not inspected']
    hard = []
    classification = {'NUMERICAL_BOOTSTRAP19': 'NUMERICAL_GUESS_ONLY',
                      'SAVED_SYNTHETIC_OBSERVATION': 'SAVED_SYNTHETIC_ONLY',
                      'LIVE_SOURCE_OBSERVATION_CANDIDATE': 'PRODUCTION_CANDIDATE_UNVERIFIED'}[c.kind]
    if c.kind != 'LIVE_SOURCE_OBSERVATION_CANDIDATE': reasons.append('WAGE_SCOPE_NOT_PRODUCTION')
    if c.kind == 'NUMERICAL_BOOTSTRAP19':
        if (ctx.entering_iteration != 1 or ctx.generated_after_iteration is not None
                or ctx.data_scope != 'NUMERICAL_GUESS' or c.execution_outcome != 'NOT_CALLED'):
            hard.append('WAGE_CONTEXT_ITERATION_MISMATCH')
        if (c.six_input_roles or any(value is not None for value in (
                c.actual_arguments_id, c.payload_arguments_id, c.actual_return_id, c.payload_output_id,
                c.invocation_claim_ref, c.runtime_source_identity, c.event_lineage_ref, c.saved_manifest_ref))):
            hard.append('WAGE_INPUT_RETURN_LINEAGE_MISMATCH')
    else:
        if ctx.generated_after_iteration is None: hard.append('WAGE_CONTEXT_ITERATION_MISMATCH')
        if c.kind == 'SAVED_SYNTHETIC_OBSERVATION' and ctx.data_scope != 'FIXED_SYNTHETIC':
            hard.append('WAGE_SCOPE_NOT_PRODUCTION')
        if c.kind == 'LIVE_SOURCE_OBSERVATION_CANDIDATE' and ctx.data_scope != 'FORMAL_INPUTS_BOUND':
            reasons.append('WAGE_SCOPE_NOT_PRODUCTION')
        if (c.execution_outcome not in ('RECORDED_ONLY', 'RETURN_OBSERVED') or c.invocation_claim_ref is None
                or (c.kind == 'LIVE_SOURCE_OBSERVATION_CANDIDATE' and c.execution_outcome != 'RETURN_OBSERVED')):
            hard.append('WAGE_ENTRY_UNKNOWN')
        roles = dict(c.six_input_roles)
        if (set(roles) != set(WAGE_INPUT_ROLES) or roles.get('generation_snapshot') != ctx.generation_snapshot_id
                or c.actual_arguments_id is None or c.actual_arguments_id != c.payload_arguments_id
                or c.actual_return_id is None or c.actual_return_id != c.payload_output_id
                or c.runtime_source_identity is None or c.event_lineage_ref is None
                or (c.kind == 'SAVED_SYNTHETIC_OBSERVATION' and c.saved_manifest_ref is None)):
            hard.append('WAGE_INPUT_RETURN_LINEAGE_MISMATCH')
    if c.output_shape != (len(ctx.province_order),): hard.append('WAGE_INPUT_RETURN_LINEAGE_MISMATCH')
    if c.output_domain_claim == 'NONPOSITIVE': hard.append('WAGE_NONPOSITIVE_FOR_CURRENT_CONSUMER')
    if c.consumer_path == 'LEGACY_SYNTHETIC_RECOMPUTATION': hard.append('LEGACY_SYNTHETIC_ADAPTER_FORBIDDEN')
    return _report(WageAdmissionReport, candidate_id=_metadata_id(c), context=ctx,
                   classification='BLOCKED' if hard else classification,
                   missing_requirements=tuple(missing), block_codes=_codes(reasons + hard))


@dataclass(frozen=True)
class GridBinding:
    instance_token: str
    before: EvidenceIdentity
    after: EvidenceIdentity
    descriptor_ref: EvidenceIdentity
    shape: tuple[int, int, int] = (20, 20, 2)
    axes: tuple[str, str, str] = ('b', 'a', 'z')

    def __post_init__(self):
        _require(_text(self.instance_token), 'GRID_METADATA_MISMATCH')
        for value in (self.before, self.after, self.descriptor_ref): _identity(value)
        _require(type(self.shape) is tuple and all(type(x) is int for x in self.shape)
                 and self.shape == (20, 20, 2) and type(self.axes) is tuple
                 and all(type(x) is str for x in self.axes) and self.axes == ('b', 'a', 'z'), 'GRID_METADATA_MISMATCH')


@dataclass(frozen=True)
class HAChainContext:
    context: WageContext
    origin: str
    origin_index: int
    wage_admission_ref: WageAdmissionReport
    input_snapshot_id: EvidenceIdentity
    grid_binding: GridBinding
    initializer_ref: EvidenceIdentity
    component_source_refs: tuple[tuple[str, EvidenceIdentity], ...]

    def __post_init__(self):
        _require(type(self.context) is WageContext and type(self.wage_admission_ref) is WageAdmissionReport,
                 'INVALID_HA_CHAIN')
        _require(type(self.origin_index) is int and 0 <= self.origin_index < len(self.context.province_order)
                 and type(self.origin) is str and self.context.province_order[self.origin_index] == self.origin,
                 'INVALID_ORIGIN_BINDING')
        _require(self.wage_admission_ref.context == self.context, 'WAGE_CONTEXT_ITERATION_MISMATCH')
        _require(type(self.grid_binding) is GridBinding, 'GRID_METADATA_MISMATCH')
        _identity(self.input_snapshot_id); _identity(self.initializer_ref)
        _role_ids(self.component_source_refs, COMPONENT_ROLES)
        _require(len(self.component_source_refs) == len(COMPONENT_ROLES), 'INVALID_ROLE_IDENTITIES')


@dataclass(frozen=True)
class HADiagnosticClaims:
    """Only identity references and raw scalar flags; no arrays or residual values."""
    status: str = 'NOT_RUN'
    hjb_raw_converged: bool | None = None
    hjb_iterations: int | None = None
    hjb_convergence_statistic: EvidenceIdentity | None = None
    hjb_equation_residual: EvidenceIdentity | None = None
    post_operator_ref: EvidenceIdentity | None = None
    kfe_original_operator_ref: EvidenceIdentity | None = None
    contaminated_system_ref: EvidenceIdentity | None = None
    kfe_raw_residual_inf: EvidenceIdentity | None = None
    density_refs: tuple[tuple[str, EvidenceIdentity], ...] = ()
    source_cell_weight: str = SOURCE_WEIGHT
    original_stationarity_residual_inf: EvidenceIdentity | None = None
    stationarity_basis: str = 'NOT_MEASURED'
    density_diagnostics: tuple[tuple[str, EvidenceIdentity], ...] = ()
    statistics_ref: EvidenceIdentity | None = None

    def __post_init__(self):
        _enum(self.status, ('NOT_RUN', 'INCOMPLETE', 'RAW_DIAGNOSTICS_RECORDED'), 'INVALID_DIAGNOSTIC_CLAIMS')
        _require(self.hjb_raw_converged is None or type(self.hjb_raw_converged) is bool, 'INVALID_DIAGNOSTIC_CLAIMS')
        _require(self.hjb_iterations is None or (type(self.hjb_iterations) is int and self.hjb_iterations > 0),
                 'INVALID_DIAGNOSTIC_CLAIMS')
        for name in ('hjb_convergence_statistic', 'hjb_equation_residual', 'post_operator_ref',
                     'kfe_original_operator_ref', 'contaminated_system_ref', 'kfe_raw_residual_inf',
                     'original_stationarity_residual_inf', 'statistics_ref'):
            _identity(getattr(self, name), optional=True)
        _role_ids(self.density_refs, DENSITY_ROLES); _role_ids(self.density_diagnostics, DENSITY_DIAGNOSTIC_ROLES)
        _enum(self.source_cell_weight, (SOURCE_WEIGHT,), 'INVALID_SOURCE_WEIGHT')
        _enum(self.stationarity_basis, ('NOT_MEASURED', 'ORIGINAL_POST_OPERATOR_NORMALIZED_DENSITY',
                                      'CONTAMINATED_SYSTEM_RAW_VECTOR'), 'INVALID_STATIONARITY_BASIS')
        if self.status == 'NOT_RUN':
            _require(all(v is None or v == () for name, v in self.__dict__.items()
                         if name not in ('status', 'source_cell_weight', 'stationarity_basis'))
                     and self.stationarity_basis == 'NOT_MEASURED', 'INVALID_DIAGNOSTIC_CLAIMS')


@dataclass(frozen=True, init=False)
class HADiagnosticRecord:
    chain: HAChainContext
    claims: HADiagnosticClaims
    record_id: EvidenceIdentity
    scope: str = 'INERT_DIAGNOSTIC_DECLARATIONS_NOT_EXECUTION_VERIFIED'
    real_execution_enabled: bool = False

    def __init__(self, *_args, **_kwargs):
        raise AdmissionBlocked('REPORT_FACTORY_REQUIRED')


def record_ha_diagnostics(chain: HAChainContext, claims: HADiagnosticClaims) -> HADiagnosticRecord:
    _require(type(chain) is HAChainContext, 'INVALID_HA_CHAIN')
    _require(type(claims) is HADiagnosticClaims, 'INVALID_DIAGNOSTIC_CLAIMS')
    # Hash the typed declarations only. Referenced bytes are never read/decoded.
    body_id = _metadata_id(claims)
    return _report(HADiagnosticRecord, chain=chain, claims=claims,
                   record_id=_metadata_id(_DiagnosticIdentity(chain, body_id)))


@dataclass(frozen=True)
class _DiagnosticIdentity:
    chain: HAChainContext
    body_id: EvidenceIdentity


@dataclass(frozen=True, init=False)
class HAQualificationReport:
    diagnostic: HADiagnosticRecord
    diagnostic_record_ref: EvidenceIdentity
    criteria_contract_ref: EvidenceIdentity | None
    assessment_state: str
    checks: tuple[tuple[str, str], ...]
    block_codes: tuple[str, ...]
    qualification_passed: bool = False
    owner_scientific_acceptance: bool = False
    raw_source_flags_preserved: bool = True

    def __init__(self, *_args, **_kwargs):
        raise AdmissionBlocked('REPORT_FACTORY_REQUIRED')


def inspect_ha_qualification(record: HADiagnosticRecord, criteria_contract_ref: EvidenceIdentity | None = None) -> HAQualificationReport:
    _require(type(record) is HADiagnosticRecord, 'INVALID_DIAGNOSTIC_RECORD')
    _identity(criteria_contract_ref, optional=True)
    q, chain = record.claims, record.chain
    reasons = [*chain.wage_admission_ref.block_codes, 'SCIENTIFIC_CRITERIA_NOT_BOUND', 'REAL_EXECUTION_DISABLED']
    hard = list(chain.wage_admission_ref.block_codes) if chain.wage_admission_ref.classification == 'BLOCKED' else []
    if chain.grid_binding.before != chain.grid_binding.after: hard.append('GRID_IDENTITY_CHANGED')
    if q.hjb_raw_converged is False: hard.append('HJB_NOT_CONVERGED')
    if q.status != 'NOT_RUN':
        if q.post_operator_ref is None or q.post_operator_ref != q.kfe_original_operator_ref:
            hard.append('OPERATOR_LINEAGE_UNVERIFIED')
        if (q.stationarity_basis == 'CONTAMINATED_SYSTEM_RAW_VECTOR'
                or (q.original_stationarity_residual_inf is not None
                    and q.stationarity_basis != 'ORIGINAL_POST_OPERATOR_NORMALIZED_DENSITY')) or (
                q.kfe_raw_residual_inf is not None and q.original_stationarity_residual_inf is None):
            hard.append('CONTAMINATED_RESIDUAL_NOT_ORIGINAL_STATIONARITY')
    checks = (
        ('grid', 'BLOCKED' if 'GRID_IDENTITY_CHANGED' in hard else 'NOT_MEASURED'),
        ('hjb', 'SOURCE_FAILED' if q.hjb_raw_converged is False else 'NOT_MEASURED'),
        ('original_stationarity', 'NOT_MEASURED' if q.original_stationarity_residual_inf is None else 'CRITERIA_UNBOUND'),
        ('density', 'NOT_MEASURED' if len(q.density_diagnostics) != len(DENSITY_DIAGNOSTIC_ROLES) else 'CRITERIA_UNBOUND'),
    )
    complete_metadata = (q.status == 'RAW_DIAGNOSTICS_RECORDED' and q.hjb_raw_converged is not None
        and q.hjb_iterations is not None and q.hjb_convergence_statistic is not None
        and q.post_operator_ref is not None and q.kfe_original_operator_ref is not None
        and q.contaminated_system_ref is not None and q.kfe_raw_residual_inf is not None
        and len(q.density_refs) == len(DENSITY_ROLES)
        and len(q.density_diagnostics) == len(DENSITY_DIAGNOSTIC_ROLES)
        and q.original_stationarity_residual_inf is not None and q.statistics_ref is not None
        and q.stationarity_basis == 'ORIGINAL_POST_OPERATOR_NORMALIZED_DENSITY')
    state = 'BLOCKED' if hard else ('DIAGNOSTICS_NOT_ASSESSED' if criteria_contract_ref is not None and complete_metadata else 'UNKNOWN')
    return _report(HAQualificationReport, diagnostic=record, diagnostic_record_ref=record.record_id,
                   criteria_contract_ref=criteria_contract_ref, assessment_state=state,
                   checks=checks, block_codes=_codes(reasons + hard))


@dataclass(frozen=True, init=False)
class BatchAdmissionReport:
    context: WageContext
    origin_reports: tuple[HAQualificationReport, ...]
    completeness: bool
    block_codes: tuple[str, ...]
    units: str
    production_capital_inputs: str
    formal_ha_accepted: bool = False
    real_execution_enabled: bool = False

    def __init__(self, *_args, **_kwargs):
        raise AdmissionBlocked('REPORT_FACTORY_REQUIRED')


def inspect_complete_batch(context: WageContext, origin_reports: tuple[HAQualificationReport, ...], *,
                           input_snapshot_id: EvidenceIdentity, grid_binding: GridBinding,
                           units: str = UNSCALED_STATS, production_capital_inputs: str = 'AT_ONLY') -> BatchAdmissionReport:
    _require(type(context) is WageContext, 'INVALID_CONTEXT')
    _require(type(origin_reports) is tuple and all(type(r) is HAQualificationReport for r in origin_reports),
             'INVALID_QUALIFICATION_REPORTS')
    _identity(input_snapshot_id)
    _require(type(grid_binding) is GridBinding, 'GRID_METADATA_MISMATCH')
    _require(_text(units) and _text(production_capital_inputs), 'INVALID_UNITS_LABEL')
    complete = (len(origin_reports) == len(context.province_order) and units == UNSCALED_STATS
                and production_capital_inputs == 'AT_ONLY')
    reference = origin_reports[0].diagnostic.chain if origin_reports else None
    for i, report in enumerate(origin_reports):
        chain = report.diagnostic.chain
        complete = complete and (chain.context == context and chain.origin_index == i
            and i < len(context.province_order) and chain.origin == context.province_order[i]
            and chain.input_snapshot_id == input_snapshot_id and chain.grid_binding == grid_binding
            and chain.initializer_ref == reference.initializer_ref
            and chain.component_source_refs == reference.component_source_refs
            and chain.wage_admission_ref.candidate_id == reference.wage_admission_ref.candidate_id)
    reasons = ['SCIENTIFIC_CRITERIA_NOT_BOUND', 'REAL_EXECUTION_DISABLED']
    for report in origin_reports:
        reasons.extend(report.block_codes)
    if not complete: reasons.append('BATCH_INCOMPLETE_OR_ORDER_MISMATCH')
    return _report(BatchAdmissionReport, context=context, origin_reports=origin_reports, completeness=bool(complete),
                   block_codes=_codes(reasons), units=units, production_capital_inputs=production_capital_inputs)


def require_real_execution(**_untrusted_flags):
    raise AdmissionBlocked('REAL_EXECUTION_DISABLED')


SAVED_SOURCE_ROLES = ('wage_producer', 'net_wage_contract', 'initializer', 'hjb', 'policy',
                      'economics', 'kfe', 'aggregation', 'grid_reference')
MAX_SAVED_METADATA_BYTES = 1024 * 1024


@dataclass(frozen=True, init=False)
class SavedWageMetadataBridge:
    receipt_id: EvidenceIdentity
    lineage_id: EvidenceIdentity
    source_bundle_metadata_id: EvidenceIdentity
    recorded_argument_sha256: str
    recorded_source_root_sha256: str
    candidate: ProductionWageCandidate
    admission: WageAdmissionReport
    missing_metadata: tuple[str, ...]
    supplement_id: EvidenceIdentity | None = None
    metadata_attachment_verified: bool = False
    expected_metadata_pins_match: bool = True
    source_bundle_metadata_hash_matches: bool = True
    scope: str = 'SAVED_METADATA_PROJECTION_ONLY_NOT_SCIENTIFIC_ACCEPTANCE'
    consumer_ready: bool = False
    real_execution_enabled: bool = False
    scientific_acceptance: bool = False
    model_activation: bool = False

    def __init__(self, *_args, **_kwargs):
        raise AdmissionBlocked('REPORT_FACTORY_REQUIRED')


def _saved_shape(value, fields):
    _require(type(value) is dict and set(value) == set(fields.split()), 'INVALID_SAVED_METADATA_SHAPE')


def _saved_digest(value, size=64):
    _require(type(value) is str and len(value) == size
             and all(c in '0123456789abcdef' for c in value), 'SAVED_METADATA_LINEAGE_MISMATCH')


def _read_pinned_metadata(raw, expected):
    _require(type(raw) is bytes and 0 < len(raw) <= MAX_SAVED_METADATA_BYTES, 'SAVED_METADATA_BYTES_REQUIRED')
    _identity(expected)
    _require(len(raw) == expected.byte_count and hashlib.sha256(raw).hexdigest() == expected.sha256,
             'SAVED_METADATA_PIN_MISMATCH')

    def pairs(items):
        value = {}
        for key, item in items:
            _require(key not in value, 'INVALID_SAVED_METADATA_JSON')
            value[key] = item
        return value

    def reject_number(_value):
        raise AdmissionBlocked('INVALID_SAVED_METADATA_JSON')

    try:
        result = json.loads(raw.decode('utf-8'), object_pairs_hook=pairs,
                            parse_float=reject_number, parse_constant=reject_number)
        _require(type(result) is dict, 'INVALID_SAVED_METADATA_JSON')
        return result
    except (ValueError, UnicodeError, RecursionError) as error:
        raise AdmissionBlocked('INVALID_SAVED_METADATA_JSON') from error


def _legacy_metadata_bytes(value):
    # The old source-bundle identity used this precise metadata encoding.
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode('utf-8')


def bridge_saved_wage_metadata(
    receipt_bytes: bytes, expected_receipt: EvidenceIdentity,
    lineage_bytes: bytes, expected_lineage: EvidenceIdentity, *,
    source_role_paths: tuple[tuple[str, str], ...], observed_manifest: EvidenceIdentity,
    related_artifacts: tuple[tuple[str, EvidenceIdentity], ...] = (),
) -> SavedWageMetadataBridge:
    """Project exactly the prior saved metadata schema, without reading payloads.

    Expected file pins and related artifact identities must come from independently
    fixed historical manifests. Related files themselves are not read here.
    Canonical source-manifest bytes are reconstructed from metadata and matched
    to the recorded hash; no argument byte size or output shape is inferred.
    """
    r = _read_pinned_metadata(receipt_bytes, expected_receipt)
    l = _read_pinned_metadata(lineage_bytes, expected_lineage)
    _saved_shape(r, 'status witness expected_manifest_sha256 saved_artifacts_verified source_files_verified '
                    'consumer_gate loaded_scientific_modules denied_import_attempts scientific_function_calls '
                    'new_workers_executing_science engineering_module_sha256 old_scientific_budget_reset')
    _saved_shape(l, 'source_receipt arguments_from_actual_frame output_from_actual_return observed_input_sha256 '
                    'observed_output_sha256 pending_envelope payload_match consumer_gate scope')
    w = r['witness']
    _saved_shape(w, 'pending witness_bundle_sha256 recorded_invocation_consistent live_execution_verified '
                    'consumer_ready model_activation scope')
    p = w['pending']
    _saved_shape(p, 'context source_bundle_sha256 inputs output_sha256 output_byte_count scope '
                    'producer_invocation_verified consumer_ready model_activation')
    c = p['context']
    _saved_shape(c, 'context_id province_order generated_after_iteration entering_iteration '
                    'input_snapshot_sha256 source_bundle_sha256 source_root_sha256')
    s = l['source_receipt']
    _saved_shape(s, 'files root_sha256 bundle_sha256 scope model_activation')
    match = l['payload_match']
    _saved_shape(match, 'identities_match consumer_ready scope')
    scope_ok = (
        r['status'] == 'PASS_PINNED_SAVED_RECORD_RECONCILIATION_ONLY'
        and w['scope'] == 'SAVED_SYNTHETIC_WAGE_OBSERVATION_RECONCILED_ONLY'
        and w['recorded_invocation_consistent'] is True
        and all(w[key] is False for key in ('live_execution_verified', 'consumer_ready', 'model_activation'))
        and p['scope'] == 'PENDING_INVOCATION_NOT_EXECUTION_VERIFIED'
        and all(p[key] is False for key in ('producer_invocation_verified', 'consumer_ready', 'model_activation'))
        and l['scope'] == 'ONE_REAL_SOURCE_FUNCTION_CALL_ON_SYNTHETIC_INPUTS_NOT_PRODUCTION_OR_ACCEPTANCE'
        and l['arguments_from_actual_frame'] is True and l['output_from_actual_return'] is True
        and s['scope'] == 'SOURCE_BYTES_VERIFIED_ONLY' and s['model_activation'] is False
        and match['scope'] == 'PAYLOAD_IDENTITY_MATCH_ONLY' and match['identities_match'] is True
        and match['consumer_ready'] is False and r['old_scientific_budget_reset'] is False)
    scope_ok = scope_ok and all(type(r[key]) is int and r[key] == value for key, value in (
        ('saved_artifacts_verified', 10), ('source_files_verified', 9), ('new_workers_executing_science', 0)))
    scope_ok = scope_ok and all(type(r[key]) is list and not r[key] for key in (
        'loaded_scientific_modules', 'denied_import_attempts', 'scientific_function_calls'))
    _require(scope_ok, 'SAVED_METADATA_SCOPE_ESCALATION')
    _identity(observed_manifest)
    _role_ids(related_artifacts, ('producer_entry_claim', 'call_ledger'))
    for value in (r['expected_manifest_sha256'], r['engineering_module_sha256'], w['witness_bundle_sha256'],
                  l['observed_input_sha256'], l['observed_output_sha256'], p['output_sha256'],
                  p['source_bundle_sha256'], c['source_bundle_sha256'], c['source_root_sha256'],
                  c['input_snapshot_sha256'], s['bundle_sha256'], s['root_sha256']):
        _saved_digest(value)
    _require(_legacy_metadata_bytes(p) == _legacy_metadata_bytes(l['pending_envelope'])
             and r['expected_manifest_sha256'] == observed_manifest.sha256
             and r['consumer_gate'] == l['consumer_gate'] == 'PRODUCER_INVOCATION_NOT_VERIFIED'
             and p['output_sha256'] == l['observed_output_sha256'], 'SAVED_METADATA_LINEAGE_MISMATCH')
    _require(type(source_role_paths) is tuple and len(source_role_paths) == 9
             and all(type(row) is tuple and len(row) == 2 and _text(row[0]) and _text(row[1])
                     for row in source_role_paths)
             and {row[0] for row in source_role_paths} == set(SAVED_SOURCE_ROLES),
             'SAVED_METADATA_SOURCE_ROLES_MISMATCH')
    _require(type(s['files']) is list and len(s['files']) == 9, 'SAVED_METADATA_SOURCE_ROLES_MISMATCH')
    for pin in s['files']:
        _saved_shape(pin, 'role git_blob sha256 byte_count')
        _enum(pin['role'], SAVED_SOURCE_ROLES, 'SAVED_METADATA_SOURCE_ROLES_MISMATCH')
        _saved_digest(pin['git_blob'], 40); _saved_digest(pin['sha256'])
        _require(type(pin['byte_count']) is int and pin['byte_count'] > 0, 'SAVED_METADATA_SOURCE_MANIFEST_MISMATCH')
    _require({pin['role'] for pin in s['files']} == set(SAVED_SOURCE_ROLES), 'SAVED_METADATA_SOURCE_ROLES_MISMATCH')
    paths = dict(source_role_paths)
    bundle = {'root_sha256': s['root_sha256'], 'files': [
        [pin['role'], paths[pin['role']], pin['git_blob'], pin['sha256'], pin['byte_count']]
        for pin in sorted(s['files'], key=lambda pin: pin['role'])]}
    bundle_bytes = _legacy_metadata_bytes(bundle)
    bundle_hash = hashlib.sha256(bundle_bytes).hexdigest()
    _require(bundle_hash == s['bundle_sha256'] == c['source_bundle_sha256'] == p['source_bundle_sha256']
             and c['source_root_sha256'] == s['root_sha256'], 'SAVED_METADATA_SOURCE_MANIFEST_MISMATCH')
    source_id = EvidenceIdentity(bundle_hash, len(bundle_bytes), 'SOURCE_BUNDLE_CANONICAL_JSON_UTF8',
                                 'HASH_MATCHED_METADATA_RECONSTRUCTION:' + expected_lineage.sha256)
    _require(type(p['inputs']) is list and len(p['inputs']) == len(WAGE_INPUT_ROLES), 'SAVED_METADATA_LINEAGE_MISMATCH')
    inputs = []
    for pin in p['inputs']:
        _saved_shape(pin, 'role sha256 byte_count')
        _enum(pin['role'], WAGE_INPUT_ROLES, 'SAVED_METADATA_LINEAGE_MISMATCH')
        _saved_digest(pin['sha256'])
        _require(type(pin['byte_count']) is int and pin['byte_count'] > 0, 'SAVED_METADATA_LINEAGE_MISMATCH')
        inputs.append((pin['role'], EvidenceIdentity(pin['sha256'], pin['byte_count'],
            'RECORDED_CANONICAL_JSON_UTF8', 'PINNED_PENDING_METADATA:' + expected_receipt.sha256)))
    _require(tuple(role for role, _ in inputs) == tuple(sorted(WAGE_INPUT_ROLES)), 'SAVED_METADATA_LINEAGE_MISMATCH')
    input_ids = dict(inputs)
    _require(input_ids['generation_snapshot'].sha256 == c['input_snapshot_sha256']
             and type(p['output_byte_count']) is int and p['output_byte_count'] > 0
             and type(c['province_order']) is list, 'SAVED_METADATA_LINEAGE_MISMATCH')
    context = WageContext(c['context_id'], tuple(c['province_order']), c['generated_after_iteration'],
        c['entering_iteration'], input_ids['generation_snapshot'], source_id, None, None, 'FIXED_SYNTHETIC')
    output_id = EvidenceIdentity(p['output_sha256'], p['output_byte_count'], 'RECORDED_CANONICAL_JSON_UTF8',
                                 'PINNED_RETURN_IDENTITY_METADATA:' + expected_lineage.sha256)
    refs = dict(related_artifacts)
    candidate = ProductionWageCandidate(context, 'SAVED_SYNTHETIC_OBSERVATION', None,
        actual_return_id=output_id, payload_output_id=output_id, six_input_roles=tuple(inputs),
        invocation_claim_ref=refs.get('producer_entry_claim'), runtime_source_identity=expected_lineage,
        event_lineage_ref=refs.get('call_ledger'), saved_manifest_ref=observed_manifest,
        execution_outcome='RECORDED_ONLY')
    missing = ['actual_arguments_byte_count', 'actual_output_shape']
    if 'producer_entry_claim' not in refs: missing.append('producer_entry_claim_reference')
    if 'call_ledger' not in refs: missing.append('call_ledger_reference')
    return _report(SavedWageMetadataBridge, receipt_id=expected_receipt, lineage_id=expected_lineage,
        source_bundle_metadata_id=source_id, recorded_argument_sha256=l['observed_input_sha256'],
        recorded_source_root_sha256=c['source_root_sha256'],
        candidate=candidate, admission=inspect_wage_candidate(candidate), missing_metadata=tuple(missing))


@dataclass(frozen=True)
class CaptureSupplementExpectation:
    """Expected identities from separately fixed manifests/governance, not the sidecar."""
    supplement: EvidenceIdentity
    entry_capture: EvidenceIdentity
    return_capture: EvidenceIdentity
    extractor_record_sha256: str

    def __post_init__(self):
        for item in (self.supplement, self.entry_capture, self.return_capture): _identity(item)
        _saved_digest(self.extractor_record_sha256)


def _supplement_span(span, capture_size, canonical_size):
    _saved_shape(span, 'start end raw_sha256')
    _require(type(span['start']) is int and type(span['end']) is int
             and 0 <= span['start'] < span['end'] <= capture_size
             and canonical_size <= span['end'] - span['start']
             and type(span['raw_sha256']) is str and len(span['raw_sha256']) == 64
             and all(c in '0123456789abcdef' for c in span['raw_sha256']), 'SUPPLEMENT_SPAN_MISMATCH')


def attach_capture_metadata_supplement(
    bridge: SavedWageMetadataBridge, supplement_bytes: bytes,
    expected: CaptureSupplementExpectation,
) -> SavedWageMetadataBridge:
    """Fill two metadata gaps only; never read/re-extract captures or admit science.

    File and extractor expectations must be independently anchored to the fixed
    prior observation manifest and accepted engineering delivery. Matching them
    verifies metadata attachment, not source/input adoption or live execution.
    """
    _require(type(bridge) is SavedWageMetadataBridge, 'INVALID_SAVED_METADATA_BRIDGE')
    _require(type(expected) is CaptureSupplementExpectation, 'INVALID_SUPPLEMENT_EXPECTATION')
    body = _read_pinned_metadata(supplement_bytes, expected.supplement)
    _require(bridge.supplement_id is None or bridge.supplement_id == expected.supplement, 'SUPPLEMENT_CONFLICT')
    _saved_shape(body, 'intent_id parent_manifest_sha256 lineage_pin extractor_code_pin method_id context supplement '
                       'capture_reads numeric_values_interpreted scientific_function_calls scientific_modules_loaded '
                       'denied_import_attempts original_scientific_function_calls old_observation_scope '
                       'consumer_ready scientific_acceptance')
    s = body['supplement']
    _saved_shape(s, 'input_capture_pins canonical_argument_sha256 canonical_argument_byte_count canonical_return_sha256 '
                    'canonical_return_byte_count actual_return_shape argument_span return_span method_id scope '
                    'numeric_values_interpreted scientific_function_calls consumer_ready real_execution_enabled scientific_acceptance')
    method = 'OPAQUE_JSON_TOKEN_METADATA_V1'
    scope_ok = (body['intent_id'] == 'CH5_TEMP31_FIXED_CAPTURE_METADATA_SUPPLEMENT_20261102_V1'
        and body['method_id'] == s['method_id'] == method
        and body['old_observation_scope'] == 'FIXED_SYNTHETIC_SOURCE_FUNCTION_OBSERVATION'
        and s['scope'] == 'SUPPLEMENTAL_METADATA_FOR_FIXED_SYNTHETIC_OBSERVATION_ONLY_NOT_PRODUCTION_OR_ACCEPTANCE'
        and all(body[key] is False for key in ('numeric_values_interpreted', 'consumer_ready', 'scientific_acceptance'))
        and all(s[key] is False for key in ('numeric_values_interpreted', 'consumer_ready', 'real_execution_enabled', 'scientific_acceptance'))
        and type(body['scientific_function_calls']) is int and body['scientific_function_calls'] == 0
        and type(s['scientific_function_calls']) is int and s['scientific_function_calls'] == 0
        and all(type(body[key]) is list and not body[key] for key in (
            'scientific_modules_loaded', 'denied_import_attempts', 'original_scientific_function_calls')))
    reads = body['capture_reads']
    _saved_shape(reads, 'entry return')
    scope_ok = scope_ok and all(type(reads[key]) is int and reads[key] == 1 for key in ('entry', 'return'))
    _require(scope_ok, 'SUPPLEMENT_SCOPE_ESCALATION')
    lineage = body['lineage_pin']
    _saved_shape(lineage, 'path bytes sha256')
    _require(lineage['path'] == 'attempt01/OBSERVED_LINEAGE_RECEIPT.json'
             and type(lineage['bytes']) is int and lineage['bytes'] == bridge.lineage_id.byte_count
             and lineage['sha256'] == bridge.lineage_id.sha256
             and body['parent_manifest_sha256'] == bridge.candidate.saved_manifest_ref.sha256,
             'SUPPLEMENT_PARENT_MISMATCH')
    ctx = bridge.candidate.context
    _saved_shape(body['context'], 'context_id province_order generated_after_iteration entering_iteration '
                                  'input_snapshot_sha256 source_bundle_sha256 source_root_sha256')
    context = {'context_id': ctx.context_id, 'province_order': ctx.province_order,
        'generated_after_iteration': ctx.generated_after_iteration, 'entering_iteration': ctx.entering_iteration,
        'input_snapshot_sha256': ctx.generation_snapshot_id.sha256, 'source_bundle_sha256': ctx.source_bundle_id.sha256,
        'source_root_sha256': bridge.recorded_source_root_sha256}
    _require(_legacy_metadata_bytes(body['context']) == _legacy_metadata_bytes(context), 'SUPPLEMENT_CONTEXT_MISMATCH')
    code = body['extractor_code_pin']
    _saved_shape(code, 'head parent tree files prior_575_and_original_565_preserved selected_code_paths pushed')
    _require(type(code['files']) is list and len(code['files']) == 2
             and code['prior_575_and_original_565_preserved'] is True and code['pushed'] is False
             and type(code['selected_code_paths']) is int and code['selected_code_paths'] == 577, 'SUPPLEMENT_EXTRACTOR_MISMATCH')
    for key in ('head', 'parent', 'tree'): _saved_digest(code[key], 40)
    for item in code['files']:
        _saved_shape(item, 'path bytes git_blob sha256')
        _require(_text(item['path']) and type(item['bytes']) is int and item['bytes'] > 0, 'SUPPLEMENT_EXTRACTOR_MISMATCH')
        _saved_digest(item['git_blob'], 40); _saved_digest(item['sha256'])
    code_digest = hashlib.sha256(_legacy_metadata_bytes({key: code[key] for key in ('head', 'tree', 'files')})).hexdigest()
    _require(code_digest == expected.extractor_record_sha256, 'SUPPLEMENT_EXTRACTOR_MISMATCH')
    pins = s['input_capture_pins']
    _require(type(pins) is list and len(pins) == 2, 'SUPPLEMENT_CAPTURE_IDENTITY_MISMATCH')
    for row, role, identity in zip(pins, ('entry', 'return'), (expected.entry_capture, expected.return_capture)):
        _saved_shape(row, 'role sha256 byte_count')
        _require(row['role'] == role and row['sha256'] == identity.sha256
                 and type(row['byte_count']) is int and row['byte_count'] == identity.byte_count,
                 'SUPPLEMENT_CAPTURE_IDENTITY_MISMATCH')
    count, shape = s['canonical_argument_byte_count'], s['actual_return_shape']
    original_return = bridge.candidate.actual_return_id
    _require(type(count) is int and count > 0 and s['canonical_argument_sha256'] == bridge.recorded_argument_sha256
             and type(s['canonical_return_byte_count']) is int and s['canonical_return_byte_count'] == original_return.byte_count
             and s['canonical_return_sha256'] == original_return.sha256
             and type(shape) is list and len(shape) == 1 and type(shape[0]) is int
             and shape[0] == len(ctx.province_order), 'SUPPLEMENT_IDENTITY_MISMATCH')
    _supplement_span(s['argument_span'], expected.entry_capture.byte_count, count)
    _supplement_span(s['return_span'], expected.return_capture.byte_count, original_return.byte_count)
    if bridge.supplement_id is not None:
        return bridge
    argument_id = EvidenceIdentity(bridge.recorded_argument_sha256, count, 'RECORDED_CANONICAL_JSON_UTF8',
                                   'PINNED_APPEND_ONLY_CAPTURE_METADATA:' + expected.supplement.sha256)
    candidate = replace(bridge.candidate, actual_arguments_id=argument_id, payload_arguments_id=argument_id,
                        output_shape=tuple(shape))
    missing = tuple(field for field in bridge.missing_metadata
                    if field not in ('actual_arguments_byte_count', 'actual_output_shape'))
    return _report(SavedWageMetadataBridge, receipt_id=bridge.receipt_id, lineage_id=bridge.lineage_id,
        source_bundle_metadata_id=bridge.source_bundle_metadata_id, recorded_argument_sha256=bridge.recorded_argument_sha256,
        recorded_source_root_sha256=bridge.recorded_source_root_sha256, candidate=candidate,
        admission=inspect_wage_candidate(candidate), missing_metadata=missing,
        supplement_id=expected.supplement, metadata_attachment_verified=True)
