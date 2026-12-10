"""A1 H/p/E interfaces and p-column scaling of supplied source labor only.

No labor kernel or HA is imported, evaluated, normalized, or replaced. Labels
and hashes describe supplied evidence; they never certify a real data panel.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from math import isfinite

from .outer_payroll_tax import _number, _require
from .temp31_binding_skeleton import BindingContext
from .temp31_wage_evidence_preflight import MAX_BYTES

ORIGIN_EMPLOYMENT_RATIO = 'RESIDENT_ORIGIN_EMPLOYMENT_DIVIDED_BY_H'
SOURCE_H_LABOR = 'CONSUMPTION_KERNEL_DESTINATION_TAX_H_SCALED_NOT_NORMALIZED'
SOURCE_DISTRIBUTION_H_LABOR = 'RAW_C_G_FRISCH_DESTINATION_TAX_H_SCALED_NOT_NORMALIZED'
SCOPE = 'SUPPLIED_A1_SCALE_ADAPTATION_NOT_REAL_DATA_OR_SCIENTIFIC_ACCEPTANCE'


@dataclass(frozen=True)
class OriginEmploymentRatio:
    context: BindingContext
    origin: str
    p: float
    h_denominator_unit_id: str
    source_reference: str
    basis: str = ORIGIN_EMPLOYMENT_RATIO


@dataclass(frozen=True)
class A1ScaleEntry:
    origin: str
    household_h: float
    employment_ratio_p: float
    enterprise_e: float
    p_source_reference: str


@dataclass(frozen=True)
class A1ScaleLedger:
    context: BindingContext
    h_unit_id: str
    entering_snapshot: bytes
    employment_inputs: tuple[OriginEmploymentRatio, ...]
    entries: tuple[A1ScaleEntry, ...]
    scope: str = field(default=SCOPE, init=False)
    real_data_accepted: bool = field(default=False, init=False)
    producer_execution_verified: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)

    @property
    def household_h_by_origin(self) -> tuple[float, ...]:
        return tuple(e.household_h for e in self.entries)

    @property
    def enterprise_e_by_origin(self) -> tuple[float, ...]:
        return tuple(e.enterprise_e for e in self.entries)


def _snapshot_population(context, raw):
    _require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, 'SEALED_SCALE_SNAPSHOT_REQUIRED')
    _require(hashlib.sha256(raw).hexdigest() == context.snapshot_sha256,
             'SCALE_SNAPSHOT_IDENTITY_MISMATCH')

    def unique(pairs):
        row = {}
        for key, value in pairs:
            _require(key not in row, 'DUPLICATE_SCALE_SNAPSHOT_KEY')
            row[key] = value
        return row

    def nonfinite(_value):
        raise ValueError('NONFINITE_SCALE_SNAPSHOT')

    try:
        rows = json.loads(raw.decode('utf-8'), object_pairs_hook=unique, parse_constant=nonfinite)
    except (UnicodeError, RecursionError, json.JSONDecodeError) as exc:
        raise ValueError('INVALID_SCALE_SNAPSHOT_ENCODING') from exc
    _require(type(rows) is list and len(rows) == len(context.province_order),
             'SCALE_SNAPSHOT_AXIS_MISMATCH')
    population = []
    for name, row in zip(context.province_order, rows):
        _require(type(row) is dict and row.get('name') == name and 'N' in row,
                 'SCALE_SNAPSHOT_ORIGIN_OR_N_MISMATCH')
        h = _number(row['N'])
        _require(h > 0.0, 'POSITIVE_SOURCE_H_REQUIRED')
        population.append(h)
    return tuple(population)


def prepare_a1_scales(
    context: BindingContext, entering_snapshot: bytes,
    employment_inputs: tuple[OriginEmploymentRatio, ...], *, h_unit_id: str,
) -> A1ScaleLedger:
    """Keep snapshot N as household H; calculate explicit resident employment E=pH.

    No p default, observed data adoption, labor-force-rate substitution, wage-bill
    inference, H-to-household-count conversion, or workplace headcount is allowed.
    The [0,1] domain describes a resident employment share, not a model threshold.
    """
    _require(type(context) is BindingContext, 'EXACT_BINDING_CONTEXT_REQUIRED')
    context.__post_init__()
    _require(type(h_unit_id) is str and bool(h_unit_id.strip()), 'EXPLICIT_H_UNIT_ID_REQUIRED')
    population = _snapshot_population(context, entering_snapshot)
    _require(type(employment_inputs) is tuple and len(employment_inputs) == len(population),
             'COMPLETE_EXPLICIT_EMPLOYMENT_INPUTS_REQUIRED')
    entries = []
    for name, h, row in zip(context.province_order, population, employment_inputs):
        _require(type(row) is OriginEmploymentRatio, 'EXACT_EMPLOYMENT_INPUT_REQUIRED')
        _require(type(row.context) is BindingContext and row.context == context,
                 'EMPLOYMENT_CONTEXT_MISMATCH')
        _require(type(row.origin) is str and row.origin == name, 'EMPLOYMENT_ORIGIN_ORDER_MISMATCH')
        _require(row.h_denominator_unit_id == h_unit_id, 'EMPLOYMENT_H_DENOMINATOR_MISMATCH')
        _require(row.basis == ORIGIN_EMPLOYMENT_RATIO, 'RESIDENT_ORIGIN_EMPLOYMENT_RATIO_REQUIRED')
        _require(type(row.source_reference) is str and bool(row.source_reference.strip()),
                 'EXPLICIT_EMPLOYMENT_SOURCE_REFERENCE_REQUIRED')
        p = _number(row.p)
        _require(0.0 <= p <= 1.0, 'RESIDENT_EMPLOYMENT_SHARE_REQUIRED')
        e = h * p
        _require(isfinite(e), 'A1_SCALE_OVERFLOW')
        entries.append(A1ScaleEntry(name, h, p, e, row.source_reference))
    return A1ScaleLedger(context, h_unit_id, entering_snapshot, employment_inputs, tuple(entries))


@dataclass(frozen=True)
class PrecomputedSourceLabor:
    context: BindingContext
    household_h_by_origin: tuple[float, ...]
    labor_destination_origin: tuple[tuple[float, ...], ...]
    semantics: str = SOURCE_H_LABOR
    consumption_snapshot_sha256_by_origin: tuple[str, ...] | None = None


@dataclass(frozen=True)
class A1ScaledLabor:
    scales: A1ScaleLedger
    source: PrecomputedSourceLabor
    labor_destination_origin: tuple[tuple[float, ...], ...]
    labor_by_destination: tuple[float, ...]
    scope: str = field(default=SCOPE, init=False)
    producer_execution_verified: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)


def apply_a1_employment_scale(scales: A1ScaleLedger, source: PrecomputedSourceLabor) -> A1ScaledLabor:
    """L_A1[j,i]=p[i]*L_S0[j,i]; source L_S0 already contains H and original q.

    H stays available separately for household wealth, consumption and fiscal
    aggregation. No q computation, column normalization, extra H/E/z, or HA
    labor substitution occurs. A zero p yields a zero column; this does not
    certify downstream positive firm labor or any scientific producer domain.
    """
    _require(type(scales) is A1ScaleLedger, 'EXACT_A1_SCALE_LEDGER_REQUIRED')
    _require(type(scales.entries) is tuple and all(type(e) is A1ScaleEntry for e in scales.entries),
             'EXACT_A1_SCALE_ENTRIES_REQUIRED')
    for e in scales.entries:
        for value in (e.household_h, e.employment_ratio_p, e.enterprise_e):
            _number(value)
    _require(all(getattr(scales, flag) is False for flag in
                 ('real_data_accepted', 'producer_execution_verified',
                  'scientific_acceptance', 'model_activation')), 'A1_CANNOT_GRANT_QUALIFICATION')
    rebuilt = prepare_a1_scales(scales.context, scales.entering_snapshot,
                               scales.employment_inputs, h_unit_id=scales.h_unit_id)
    _require(rebuilt == scales, 'A1_SCALE_CONTENT_MISMATCH')
    _require(type(source) is PrecomputedSourceLabor, 'EXACT_PRECOMPUTED_SOURCE_LABOR_REQUIRED')
    _require(type(source.context) is BindingContext and source.context == scales.context,
             'SOURCE_LABOR_CONTEXT_MISMATCH')
    _require(source.semantics in (SOURCE_H_LABOR, SOURCE_DISTRIBUTION_H_LABOR),
             'ORIGINAL_H_SCALED_SOURCE_LABOR_REQUIRED')
    n = len(scales.entries)
    if source.semantics == SOURCE_DISTRIBUTION_H_LABOR:
        pins = source.consumption_snapshot_sha256_by_origin
        _require(type(pins) is tuple and len(pins) == n
                 and all(type(pin) is str and len(pin) == 64 for pin in pins),
                 'COMPLETE_CONSUMPTION_SNAPSHOT_PINS_REQUIRED')
    _require(type(source.household_h_by_origin) is tuple
             and len(source.household_h_by_origin) == n, 'SOURCE_LABOR_H_MISMATCH')
    h_values = tuple(_number(h) for h in source.household_h_by_origin)
    _require(h_values == scales.household_h_by_origin, 'SOURCE_LABOR_H_MISMATCH')
    matrix = source.labor_destination_origin
    _require(type(matrix) is tuple and len(matrix) == n
             and all(type(row) is tuple and len(row) == n for row in matrix),
             'SOURCE_LABOR_MATRIX_SHAPE_MISMATCH')
    scaled = []
    for row in matrix:
        values = tuple(_number(v) for v in row)
        _require(all(v >= 0.0 for v in values), 'NONNEGATIVE_SOURCE_LABOR_REQUIRED')
        scaled.append(tuple(v * e.employment_ratio_p for v, e in zip(values, scales.entries)))
    result = tuple(scaled)
    supply = tuple(sum(row) for row in result)
    _require(all(isfinite(v) for v in supply), 'A1_LABOR_OVERFLOW')
    return A1ScaledLabor(scales, source, result, supply)
