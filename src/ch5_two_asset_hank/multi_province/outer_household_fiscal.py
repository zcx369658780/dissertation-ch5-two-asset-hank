"""Aggregate supplied household fiscal flows by H once, outside the frozen HA.

Unit/context checks validate declarations, not real data or producer execution.
No AtTax reconstruction, household input mutation, or full Govinc is provided.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from numbers import Real

from .temp31_binding_skeleton import BindingContext

PER_H = 'HOUSEHOLD_FLOWS_PER_H_UNSCALED_BY_POPULATION'
HOUSEHOLD_H = 'HOUSEHOLD_POPULATION_H_NOT_EMPLOYMENT_E'
SCOPE = 'SUPPLIED_HOUSEHOLD_FISCAL_AGGREGATION_NOT_FULL_FISCAL_CLOSURE'


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def _number(value: object) -> float:
    _require(not isinstance(value, bool) and isinstance(value, Real), 'FINITE_REAL_REQUIRED')
    try:
        result = float(value)
    except (OverflowError, ValueError) as exc:
        raise ValueError('FINITE_REAL_REQUIRED') from exc
    _require(isfinite(result), 'FINITE_REAL_REQUIRED')
    return result


@dataclass(frozen=True)
class HouseholdFiscalUnits:
    """Shared H denominator, money and flow period IDs; never conversion factors."""
    h_unit_id: str
    money_unit_id: str
    period_unit_id: str

    def __post_init__(self) -> None:
        _require(all(type(x) is str and bool(x.strip()) for x in
                     (self.h_unit_id, self.money_unit_id, self.period_unit_id)),
                 'EXPLICIT_FISCAL_UNIT_IDS_REQUIRED')


@dataclass(frozen=True)
class OriginHouseholdFiscalInput:
    context: BindingContext
    origin: str
    units: HouseholdFiscalUnits
    household_scale_h: float
    transfer_per_h: float
    asset_return_gap_per_h: float
    amount_basis: str = PER_H
    scale_basis: str = HOUSEHOLD_H


@dataclass(frozen=True)
class OriginHouseholdFiscalEntry:
    origin: str
    household_scale_h: float
    transfer_per_h: float
    asset_return_gap_per_h: float
    provincial_transfer_total: float
    provincial_asset_gap_revenue: float


@dataclass(frozen=True)
class HouseholdFiscalLedger:
    context: BindingContext
    units: HouseholdFiscalUnits
    entries: tuple[OriginHouseholdFiscalEntry, ...]
    total_transfers: float
    total_asset_gap_revenue: float
    scope: str = field(default=SCOPE, init=False)
    producer_execution_verified: bool = field(default=False, init=False)
    physical_units_verified: bool = field(default=False, init=False)
    full_fiscal_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)


def aggregate_household_fiscal_flows(
    expected_context: BindingContext,
    expected_units: HouseholdFiscalUnits,
    origin_inputs: tuple[OriginHouseholdFiscalInput, ...],
) -> HouseholdFiscalLedger:
    """Copy per-H flows and form provincial H*Tt and H*AtTax, preserving signs.

    H must use the declared per-H denominator, not employment E or an invented
    household-size conversion. Already aggregated amounts are rejected. Unit
    IDs do not establish physical units or source qualification. No tax rate,
    payroll, wage, z, density, solver callback or government-balance target is
    accepted; household inputs and original AtTax reconstruction stay intact.
    """
    _require(type(expected_context) is BindingContext, 'EXACT_BINDING_CONTEXT_REQUIRED')
    expected_context.__post_init__()
    _require(type(expected_units) is HouseholdFiscalUnits, 'EXACT_FISCAL_UNITS_REQUIRED')
    expected_units.__post_init__()
    _require(type(origin_inputs) is tuple
             and len(origin_inputs) == len(expected_context.province_order),
             'COMPLETE_ORIGIN_TUPLE_REQUIRED')
    entries = []
    for origin, row in zip(expected_context.province_order, origin_inputs):
        _require(type(row) is OriginHouseholdFiscalInput, 'EXACT_HOUSEHOLD_FISCAL_INPUT_REQUIRED')
        _require(type(row.context) is BindingContext, 'EXACT_BINDING_CONTEXT_REQUIRED')
        row.context.__post_init__()
        _require(row.context == expected_context, 'FISCAL_CONTEXT_MISMATCH')
        _require(type(row.origin) is str and row.origin == origin, 'FISCAL_ORIGIN_ORDER_MISMATCH')
        _require(type(row.units) is HouseholdFiscalUnits, 'EXACT_FISCAL_UNITS_REQUIRED')
        row.units.__post_init__()
        _require(row.units == expected_units, 'FISCAL_UNIT_IDS_MISMATCH')
        _require(row.amount_basis == PER_H, 'UNSCALED_PER_H_FLOWS_REQUIRED')
        _require(row.scale_basis == HOUSEHOLD_H, 'HOUSEHOLD_H_SCALE_REQUIRED')
        h, transfer, gap = map(_number, (row.household_scale_h, row.transfer_per_h,
                                       row.asset_return_gap_per_h))
        _require(h >= 0.0, 'NONNEGATIVE_H_REQUIRED')
        transfer_total, gap_total = h * transfer, h * gap
        _require(isfinite(transfer_total) and isfinite(gap_total), 'FISCAL_AGGREGATION_OVERFLOW')
        entries.append(OriginHouseholdFiscalEntry(origin, h, transfer, gap,
                                                  transfer_total, gap_total))
    transfers = sum(row.provincial_transfer_total for row in entries)
    revenue = sum(row.provincial_asset_gap_revenue for row in entries)
    _require(isfinite(transfers) and isfinite(revenue), 'FISCAL_AGGREGATION_OVERFLOW')
    return HouseholdFiscalLedger(expected_context, expected_units, tuple(entries), transfers, revenue)
