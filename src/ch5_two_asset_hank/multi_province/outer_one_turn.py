"""Assemble one outer turn from supplied stage data, with no model dispatch.

The existing O2 batch is read through its field interface without importing its
model-dependent factory. Structural compatibility is not O2 runtime validation
or scientific qualification. All original producer/consumer gates stay closed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from math import isfinite
from types import MappingProxyType
from typing import Mapping

from .outer_a1_scale import A1ScaleLedger, A1ScaledLabor, PrecomputedSourceLabor, apply_a1_employment_scale
from .outer_fiscal_ledger import FirmFiscalInput, ProvincialFiscalLedger, compose_provincial_fiscal_ledger
from .outer_household_fiscal import (
    HouseholdFiscalUnits, OriginHouseholdFiscalInput, aggregate_household_fiscal_flows,
)
from .outer_payroll_tax import DestinationPayrollInput, _number, _require, account_worksite_payroll_tax
from .outer_production_wage_bridge import ProductionWageRecord, validate_production_wage_record
from .temp31_binding_skeleton import BindingContext
from .temp31_wage_evidence_preflight import MAX_BYTES, WAGE_INPUT_ROLES, WageInputPayload

O2_SCOPE = 'PRECOMPUTED_BATCH_ROUTING_ONLY_NOT_HA_EXECUTION_OR_ACCEPTANCE'
SCOPE = 'SUPPLIED_OUTER_ONE_TURN_ASSEMBLY_NOT_MODEL_EXECUTION_OR_ACCEPTANCE'
FIRM_FIELDS = ('Kt', 'Lt', 'Yt', 'mt', 'KNratio', 'wt0', 'wjt', 'rk', 'Thetat',
               'It', 'PIt', 'Corptax', 'ra0', 'ra', 'Govinc')


def _vector(values, n):
    try:
        result = tuple(_number(v) for v in values)
    except TypeError as exc:
        raise ValueError('OUTER_VECTOR_REQUIRED') from exc
    _require(len(result) == n, 'OUTER_VECTOR_LENGTH_MISMATCH')
    return result


def _matrix(values, n):
    _require(type(values) is tuple and len(values) == n, 'OUTER_MATRIX_REQUIRED')
    return tuple(_vector(row, n) for row in values)


def _json(raw):
    _require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, 'SEALED_OUTER_PAYLOAD_REQUIRED')

    def unique(pairs):
        result = {}
        for key, value in pairs:
            _require(key not in result, 'DUPLICATE_OUTER_PAYLOAD_KEY')
            result[key] = value
        return result

    def nonfinite(_value):
        raise ValueError('NONFINITE_OUTER_PAYLOAD')

    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=unique, parse_constant=nonfinite)
    except (UnicodeError, RecursionError, json.JSONDecodeError) as exc:
        raise ValueError('INVALID_OUTER_PAYLOAD_ENCODING') from exc


def _context(actual, expected):
    _require(type(actual) is BindingContext and actual == expected, 'OUTER_STAGE_CONTEXT_MISMATCH')


def _freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({k: _freeze(v) for k, v in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(v) for v in value)
    return value


@dataclass(frozen=True)
class SuppliedLaborStage:
    source: PrecomputedSourceLabor
    consumption_input: tuple[float, ...]
    entering_firm_wages_input: tuple[float, ...]
    destination_taxes_input: tuple[float, ...]
    phi_destination_origin: tuple[tuple[float, ...], ...]
    sigma_destination_origin: tuple[tuple[float, ...], ...]


@dataclass(frozen=True)
class SuppliedCapitalStage:
    context: BindingContext
    units: HouseholdFiscalUnits
    household_h_input: tuple[float, ...]
    household_at_input: tuple[float, ...]
    entering_firm_ra_input: tuple[float, ...]
    inter_province_ratio_input: tuple[float, ...]
    kt_supply: tuple[float, ...]
    household_rah_next: tuple[float, ...]


@dataclass(frozen=True)
class SuppliedFirmStage:
    context: BindingContext
    province: str
    units: HouseholdFiscalUnits
    kt_supply_input: float
    lt_supply_input: float
    values: Mapping[str, float]


@dataclass(frozen=True)
class PreparedFirmLaborInputs:
    context: BindingContext
    province: str
    units: HouseholdFiscalUnits
    province_state: Mapping[str, object]
    previous_firm_labor: float
    current_firm_labor: float
    scope: str = field(default='PREPARED_FIRM_INPUTS_NOT_PRODUCER_EXECUTION', init=False)
    consumer_ready: bool = field(default=False, init=False)
    producer_execution_verified: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    formal_ha_accepted: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)
    Results: bool = field(default=False, init=False)
    REAL_GE: bool = field(default=False, init=False)


@dataclass(frozen=True)
class SuppliedWageStage:
    record: ProductionWageRecord
    input_payloads: tuple[WageInputPayload, ...]
    phi_l: float
    alphal: float


@dataclass(frozen=True)
class SuppliedMonetaryStage:
    context: BindingContext
    period_unit_id: str
    it: float
    rb: float


@dataclass(frozen=True)
class OuterOneTurnAssembly:
    context: BindingContext
    next_entering_iteration: int
    household_values: Mapping[str, tuple[float, ...]]
    a1_labor: A1ScaledLabor
    fiscal: ProvincialFiscalLedger
    next_wage_record: ProductionWageRecord
    bond_interest_by_origin: tuple[float, ...]
    GovSurplus: float
    next_state: tuple[Mapping[str, object], ...]
    scope: str = field(default=SCOPE, init=False)
    real_execution_enabled: bool = field(default=False, init=False)
    consumer_ready: bool = field(default=False, init=False)
    formal_ha_accepted: bool = field(default=False, init=False)
    real_data_accepted: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)


def _household_view(batch, scales):
    """Read O2's existing fields; do not impersonate its factory or qualification."""
    context = scales.context
    n = len(context.province_order)
    try:
        for container in (batch, batch.prepared):
            _require(container.scope == O2_SCOPE and all(getattr(container, name) is False for name in
                     ('consumer_ready', 'real_execution_enabled', 'formal_ha_accepted')),
                     'O2_STRUCTURAL_SCOPE_REQUIRED')
        _context(batch.prepared.context, context)
        _require(batch.prepared.entering_snapshot == scales.entering_snapshot,
                 'O2_A1_ENTERING_SNAPSHOT_MISMATCH')
        outputs = batch.household_outputs
        values = {name: _vector(getattr(outputs, name), n)
                  for name in ('ct', 'household_lt', 'at', 'bt', 'at_tax')}
        _require(all(v > 0 for v in values['ct']) and all(v >= 0 for v in values['household_lt'])
                 and all(v >= 0 for v in values['at']), 'ORIGINAL_HOUSEHOLD_OUTPUT_DOMAIN_REQUIRED')
        _require(type(outputs.converged) is tuple and len(outputs.converged) == n
                 and all(v is True for v in outputs.converged), 'O2_ORIGINAL_CONVERGENCE_REQUIRED')
        _require(type(outputs.diagnostics) is tuple and len(outputs.diagnostics) == n,
                 'O2_COMPLETE_DIAGNOSTICS_REQUIRED')
        for i, name in enumerate(context.province_order):
            d = outputs.diagnostics[i]
            _require(d['scope'] == O2_SCOPE and d['origin'] == name
                     and type(d['origin_index']) is int and d['origin_index'] == i
                     and type(d['iteration']) is int and d['iteration'] == context.entering_iteration
                     and d['entering_snapshot_sha256'] == context.snapshot_sha256
                     and d['scientific_execution_verified'] is False,
                     'O2_DIAGNOSTIC_BINDING_MISMATCH')
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError('O2_BATCH_FIELD_INTERFACE_REQUIRED') from exc
    return values


def prepare_firm_labor_inputs(household_batch, a1_labor: A1ScaledLabor, *, units: HouseholdFiscalUnits):
    """Prepare original firm data without calling a producer or reusing its output.

    Lt_prev comes only from the entering snapshot's previous destination firm
    labor. Current household labor is never substituted. These are supplied
    input bindings, not evidence of a real prior firm call or equal labor units.
    Original AtTax is copied per H; all other province fields are preserved.
    """
    _require(type(a1_labor) is A1ScaledLabor and type(a1_labor.scales) is A1ScaleLedger,
             'EXACT_A1_LABOR_REQUIRED')
    rebuilt = apply_a1_employment_scale(a1_labor.scales, a1_labor.source)
    _require(rebuilt == a1_labor, 'A1_LABOR_CONTENT_MISMATCH')
    _require(type(units) is HouseholdFiscalUnits, 'EXACT_FISCAL_UNITS_REQUIRED')
    units.__post_init__()
    scales = a1_labor.scales
    _require(units.h_unit_id == scales.h_unit_id, 'FIRM_LABOR_H_UNIT_MISMATCH')
    values = _household_view(household_batch, scales)
    rows = _json(scales.entering_snapshot)
    prepared = []
    for i, name in enumerate(scales.context.province_order):
        _require('Lt_prev' in rows[i], 'PREVIOUS_FIRM_LABOR_REQUIRED')
        previous = _number(rows[i]['Lt_prev'])
        province = dict(rows[i])
        province['AtTax'] = values['at_tax'][i]
        prepared.append(PreparedFirmLaborInputs(
            scales.context, name, units, _freeze(province), previous,
            rebuilt.labor_by_destination[i]))
    return tuple(prepared)


def _wage_stage(stage, context, snapshot, firm_wages, taxes, phi, sigma):
    _require(type(stage) is SuppliedWageStage, 'EXACT_WAGE_STAGE_REQUIRED')
    wages = validate_production_wage_record(stage.record)
    c = stage.record.envelope.context
    _require(c.context_id == context.context_id and c.province_order == context.province_order
             and c.generated_after_iteration == context.entering_iteration
             and c.entering_iteration == context.entering_iteration + 1
             and c.input_snapshot_sha256 == context.snapshot_sha256
             and c.source_bundle_sha256 == context.source_bundle_sha256,
             'NEXT_WAGE_CONTEXT_OR_TIMING_MISMATCH')
    _require(type(stage.input_payloads) is tuple and len(stage.input_payloads) == len(WAGE_INPUT_ROLES)
             and all(type(p) is WageInputPayload for p in stage.input_payloads)
             and {p.role for p in stage.input_payloads} == set(WAGE_INPUT_ROLES),
             'COMPLETE_WAGE_INPUT_PAYLOADS_REQUIRED')
    raw = {p.role: p.data for p in stage.input_payloads}
    for pin in stage.record.envelope.inputs:
        data = raw[pin.role]
        _require(type(data) is bytes and len(data) == pin.byte_count
                 and hashlib.sha256(data).hexdigest() == pin.sha256, 'WAGE_INPUT_PAYLOAD_PIN_MISMATCH')
    _require(raw['generation_snapshot'] == snapshot, 'WAGE_GENERATION_SNAPSHOT_MISMATCH')
    n = len(context.province_order)
    _require(_vector(_json(raw['gross_firm_wages']), n) == firm_wages
             and _vector(_json(raw['destination_taxes']), n) == taxes,
             'WAGE_CURRENT_FIRM_OR_TAX_INPUT_MISMATCH')
    payload_phi = _json(raw['phi_destination_origin'])
    payload_sigma = _json(raw['sigma_destination_origin'])
    _require(type(payload_phi) is list and type(payload_sigma) is list,
             'WAGE_MATRIX_PAYLOAD_REQUIRED')
    _require(_matrix(tuple(payload_phi), n) == phi and _matrix(tuple(payload_sigma), n) == sigma,
             'WAGE_PHI_OR_SIGMA_INPUT_MISMATCH')
    preferences = _json(raw['preferences'])
    _require(type(preferences) is dict and set(preferences) == {'phi_l', 'alphal'},
             'EXPLICIT_WAGE_PREFERENCES_REQUIRED')
    elasticity, weight = _number(stage.phi_l), _number(stage.alphal)
    _require(elasticity > 0 and weight > 0 and _number(preferences['phi_l']) == elasticity
             and _number(preferences['alphal']) == weight, 'WAGE_PREFERENCES_MISMATCH')
    return wages


def assemble_precomputed_outer_one_turn(
    household_batch, scales: A1ScaleLedger, labor: SuppliedLaborStage,
    capital: SuppliedCapitalStage, firms: tuple[SuppliedFirmStage, ...],
    wage: SuppliedWageStage, monetary: SuppliedMonetaryStage, *, units: HouseholdFiscalUnits,
) -> OuterOneTurnAssembly:
    """Join supplied stage results; never invoke a capital/firm/wage/HA producer.

    The O2 batch uses its existing prepared/output fields, copied to immutable
    tuples. Staged output declarations are checked against corresponding input
    values, not recomputed scientific equations. Only adopted engineering A1
    scaling and fiscal accounts are calculated. No runner/callback is accepted.
    """
    _require(type(scales) is A1ScaleLedger and type(labor) is SuppliedLaborStage,
             'EXACT_A1_AND_LABOR_STAGE_REQUIRED')
    a1 = apply_a1_employment_scale(scales, labor.source)
    context = scales.context
    n = len(context.province_order)
    _require(type(units) is HouseholdFiscalUnits, 'EXACT_FISCAL_UNITS_REQUIRED')
    units.__post_init__()
    _require(units.h_unit_id == scales.h_unit_id, 'ONE_TURN_H_UNIT_MISMATCH')
    values = _household_view(household_batch, scales)
    rows = _json(scales.entering_snapshot)
    required = ('name', 'N', 'tau', 'Tt', 'wjt', 'ra', 'inter_prv_ratio', 'GovInv', 'Yt', 'Zt', 'pit')
    if labor.source.semantics == 'RAW_C_G_FRISCH_DESTINATION_TAX_H_SCALED_NOT_NORMALIZED':
        snapshots = getattr(household_batch, 'consumption_snapshots', None)
        requests = getattr(household_batch.prepared, 'requests', None)
        _require(type(snapshots) is tuple and len(snapshots) == n
                 and type(requests) is tuple and len(requests) == n
                 and all(s is not None and s.request is requests[i]
                         and s.inputs is requests[i].inputs for i, s in enumerate(snapshots))
                 and tuple(s.snapshot_sha256 for s in snapshots)
                     == labor.source.consumption_snapshot_sha256_by_origin,
                 'DISTRIBUTION_LABOR_SNAPSHOT_HANDOFF_MISMATCH')
    _require(all(all(key in row for key in required) for row in rows), 'COMPLETE_ENTERING_OUTER_STATE_REQUIRED')
    _require(all(row[key] is False for row in rows for key in
                 ('consumer_ready', 'formal_ha_accepted', 'scientific_acceptance',
                  'model_activation', 'REAL_GE', 'Results') if key in row),
             'ENTERING_STATE_CANNOT_GRANT_QUALIFICATION')
    old = {key: tuple(_number(row[key]) for row in rows) for key in required if key != 'name'}
    _require(_vector(labor.consumption_input, n) == values['ct']
             and _vector(labor.entering_firm_wages_input, n) == old['wjt']
             and _vector(labor.destination_taxes_input, n) == old['tau'],
             'SOURCE_LABOR_INPUT_HANDOFF_MISMATCH')
    phi, sigma = _matrix(labor.phi_destination_origin, n), _matrix(labor.sigma_destination_origin, n)
    _require(all(v > 0 for row in phi for v in row), 'POSITIVE_PHI_REQUIRED')
    _require(type(capital) is SuppliedCapitalStage and type(capital.units) is HouseholdFiscalUnits
             and capital.units == units, 'CAPITAL_STAGE_UNITS_REQUIRED')
    _context(capital.context, context)
    _require(_vector(capital.household_h_input, n) == scales.household_h_by_origin
             and _vector(capital.household_at_input, n) == values['at']
             and _vector(capital.entering_firm_ra_input, n) == old['ra']
             and _vector(capital.inter_province_ratio_input, n) == old['inter_prv_ratio'],
             'CAPITAL_INPUT_HANDOFF_MISMATCH')
    kt_supply, rah_next = _vector(capital.kt_supply, n), _vector(capital.household_rah_next, n)
    _require(type(firms) is tuple and len(firms) == n, 'COMPLETE_FIRM_STAGES_REQUIRED')
    firm_values = []
    for i, stage in enumerate(firms):
        _require(type(stage) is SuppliedFirmStage, 'EXACT_FIRM_STAGE_REQUIRED')
        _context(stage.context, context)
        _require(stage.province == context.province_order[i] and type(stage.units) is HouseholdFiscalUnits
                 and stage.units == units, 'FIRM_AXIS_OR_UNIT_MISMATCH')
        _require(_number(stage.kt_supply_input) == kt_supply[i]
                 and _number(stage.lt_supply_input) == a1.labor_by_destination[i],
                 'FIRM_CAPITAL_OR_A1_LABOR_HANDOFF_MISMATCH')
        _require(isinstance(stage.values, Mapping) and set(stage.values) == set(FIRM_FIELDS),
                 'EXACT_SOURCE_FIRM_OUTPUT_FIELDS_REQUIRED')
        f = {key: _number(stage.values[key]) for key in FIRM_FIELDS}
        _require(f['Lt'] == a1.labor_by_destination[i] and f['Lt'] > 0
                 and f['Kt'] == kt_supply[i] + old['GovInv'][i] and f['Kt'] > 0,
                 'FIRM_OUTPUT_SUPPLY_MISMATCH')
        firm_values.append(f)
    wages = _wage_stage(wage, context, scales.entering_snapshot,
                        tuple(f['wjt'] for f in firm_values), old['tau'], phi, sigma)
    _require(type(monetary) is SuppliedMonetaryStage, 'EXACT_MONETARY_STAGE_REQUIRED')
    _context(monetary.context, context)
    _require(monetary.period_unit_id == units.period_unit_id, 'MONETARY_PERIOD_UNIT_MISMATCH')
    nominal, rb = _number(monetary.it), _number(monetary.rb)
    payroll = account_worksite_payroll_tax(context, tuple(DestinationPayrollInput(
        context, name, old['tau'][i], firm_values[i]['wjt'], a1.labor_by_destination[i])
        for i, name in enumerate(context.province_order)))
    household = aggregate_household_fiscal_flows(context, units, tuple(OriginHouseholdFiscalInput(
        context, name, units, scales.household_h_by_origin[i], old['Tt'][i], values['at_tax'][i])
        for i, name in enumerate(context.province_order)))
    fiscal = compose_provincial_fiscal_ledger(context, units, payroll, household, tuple(FirmFiscalInput(
        context, name, units, firm_values[i]['Corptax'], old['GovInv'][i], firm_values[i]['ra'],
        firm_values[i]['wjt']) for i, name in enumerate(context.province_order)),
        payroll_money_unit_id=units.money_unit_id, payroll_period_unit_id=units.period_unit_id)
    interest = tuple(values['bt'][i] * rb * scales.household_h_by_origin[i] for i in range(n))
    surplus = sum(fiscal.entries[i].Govinc - interest[i] for i in range(n))
    _require(all(isfinite(v) for v in interest) and isfinite(surplus), 'OUTER_FISCAL_DIAGNOSTIC_OVERFLOW')
    updated = []
    for i, row in enumerate(rows):
        state = dict(row)
        state.update(firm_values[i])
        state.update({'Ct': values['ct'][i], 'At': values['at'][i], 'Bt': values['bt'][i],
            'AtTax': values['at_tax'][i], 'convergent': True,
            'Lt_supply': a1.labor_by_destination[i], 'Kt_supply': kt_supply[i],
            'rah': rah_next[i], 'w': wages[i], 'it': nominal, 'rb': rb,
            'Yt_1': old['Yt'][i], 'Kt_prev': firm_values[i]['Kt'], 'Lt_prev': firm_values[i]['Lt'],
            'Zt_1': old['Zt'][i], 'pit_1': old['pit'][i], 'Govinc': fiscal.entries[i].Govinc})
        updated.append(_freeze(state))
    return OuterOneTurnAssembly(context, context.entering_iteration + 1, MappingProxyType(values),
                                a1, fiscal, wage.record, interest, surplus, tuple(updated))
