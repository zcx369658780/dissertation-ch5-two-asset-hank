"""Compose supplied provincial fiscal amounts without executing the model.

Govinc here is before the separate national bond-interest diagnostic. It is
neither a balanced-budget constraint nor evidence of full fiscal/GE acceptance.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite

from .outer_household_fiscal import (
    HouseholdFiscalLedger, HouseholdFiscalUnits, OriginHouseholdFiscalEntry,
    OriginHouseholdFiscalInput, aggregate_household_fiscal_flows,
)
from .outer_payroll_tax import (
    DestinationPayrollEntry, DestinationPayrollInput, PayrollTaxLedger,
    _number, _require, account_worksite_payroll_tax,
)
from .temp31_binding_skeleton import BindingContext

ADJUSTED_CORPTAX = 'EXISTING_CORPTAX_INCLUDING_ORIGINAL_CLIPPING_ADJUSTMENTS'
INVESTMENT_TIMING = 'ENTERING_GOVINV_TIMES_CURRENT_FIRM_OUTPUT_RA'
SCOPE = 'SUPPLIED_PROVINCIAL_FISCAL_AMOUNTS_NOT_SCIENTIFIC_ACCEPTANCE'


@dataclass(frozen=True)
class FirmFiscalInput:
    context: BindingContext
    province: str
    units: HouseholdFiscalUnits
    corptax: float
    gov_inv: float
    ra: float
    gross_firm_wage: float
    corptax_semantics: str = ADJUSTED_CORPTAX
    investment_timing: str = INVESTMENT_TIMING


@dataclass(frozen=True)
class ProvincialFiscalEntry:
    province: str
    gross_firm_wage: float
    corptax: float
    wage_tax: float
    asset_gap_revenue: float
    government_investment_income: float
    transfer_total: float
    Govinc: float


@dataclass(frozen=True)
class ProvincialFiscalLedger:
    context: BindingContext
    units: HouseholdFiscalUnits
    entries: tuple[ProvincialFiscalEntry, ...]
    total_Govinc: float
    scope: str = field(default=SCOPE, init=False)
    producer_execution_verified: bool = field(default=False, init=False)
    physical_units_verified: bool = field(default=False, init=False)
    full_fiscal_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)


def _check_subledgers(context, units, payroll, household) -> None:
    """Rebuild only engineering ledgers from supplied raw fields, never producers."""
    _require(type(payroll) is PayrollTaxLedger and type(household) is HouseholdFiscalLedger,
             'EXACT_FISCAL_SUBLEDGERS_REQUIRED')
    for ledger in (payroll, household):
        _require(type(ledger.context) is BindingContext and ledger.context == context,
                 'FISCAL_SUBLEDGER_CONTEXT_MISMATCH')
        _require(type(ledger.entries) is tuple
                 and len(ledger.entries) == len(context.province_order),
                 'COMPLETE_FISCAL_SUBLEDGER_REQUIRED')
        _require(all(getattr(ledger, flag) is False for flag in
                     ('producer_execution_verified', 'full_fiscal_ready',
                      'scientific_acceptance', 'model_activation')),
                 'SUBLEDGER_CANNOT_GRANT_QUALIFICATION')
    _require(type(household.units) is HouseholdFiscalUnits and household.units == units,
             'FISCAL_UNIT_IDS_MISMATCH')
    _require(household.physical_units_verified is False, 'SUBLEDGER_CANNOT_GRANT_QUALIFICATION')
    _require(all(type(e) is DestinationPayrollEntry for e in payroll.entries)
             and all(type(e) is OriginHouseholdFiscalEntry for e in household.entries),
             'EXACT_FISCAL_SUBLEDGER_ENTRIES_REQUIRED')
    for e in payroll.entries:
        for value in (e.gross_payroll, e.wage_tax, e.legacy_labor_times_tax):
            _number(value)
    for e in household.entries:
        _number(e.provincial_transfer_total)
        _number(e.provincial_asset_gap_revenue)
    for value in (payroll.total_gross_payroll, payroll.total_wage_tax,
                  household.total_transfers, household.total_asset_gap_revenue):
        _number(value)
    rebuilt_payroll = account_worksite_payroll_tax(context, tuple(
        DestinationPayrollInput(context, e.destination, e.tax_rate, e.gross_firm_wage,
                                e.a1_aggregated_labor) for e in payroll.entries))
    rebuilt_household = aggregate_household_fiscal_flows(context, units, tuple(
        OriginHouseholdFiscalInput(context, e.origin, units, e.household_scale_h,
                                  e.transfer_per_h, e.asset_return_gap_per_h)
        for e in household.entries))
    _require(rebuilt_payroll == payroll and rebuilt_household == household,
             'FISCAL_SUBLEDGER_CONTENT_MISMATCH')


def compose_provincial_fiscal_ledger(
    expected_context: BindingContext,
    expected_units: HouseholdFiscalUnits,
    payroll: PayrollTaxLedger,
    household: HouseholdFiscalLedger,
    firm_inputs: tuple[FirmFiscalInput, ...],
    *,
    payroll_money_unit_id: str,
    payroll_period_unit_id: str,
) -> ProvincialFiscalLedger:
    """Join by province: Corptax + wage tax + H*AtTax + GovInv*ra - H*Tt.

    Payroll declares its amount units explicitly since its original ledger has
    no unit-ID fields. Labels are not source or physical-unit attestations.
    Existing Corptax already includes clipping adjustments; add none again.
    No H/p/z/sigma, legacy L*tau, old Govinc, or bond interest is added here.
    Firm inputs are supplied entering GovInv and current output ra/Corptax;
    no firm arithmetic, tax producer, household, or solver is executed.
    """
    _require(type(expected_context) is BindingContext, 'EXACT_BINDING_CONTEXT_REQUIRED')
    expected_context.__post_init__()
    _require(type(expected_units) is HouseholdFiscalUnits, 'EXACT_FISCAL_UNITS_REQUIRED')
    expected_units.__post_init__()
    _require(type(payroll_money_unit_id) is str
             and payroll_money_unit_id == expected_units.money_unit_id
             and type(payroll_period_unit_id) is str
             and payroll_period_unit_id == expected_units.period_unit_id,
             'PAYROLL_AMOUNT_UNIT_IDS_MISMATCH')
    _check_subledgers(expected_context, expected_units, payroll, household)
    _require(type(firm_inputs) is tuple and len(firm_inputs) == len(expected_context.province_order),
             'COMPLETE_FIRM_FISCAL_TUPLE_REQUIRED')
    entries = []
    for index, province in enumerate(expected_context.province_order):
        row = firm_inputs[index]
        _require(type(row) is FirmFiscalInput, 'EXACT_FIRM_FISCAL_INPUT_REQUIRED')
        _require(type(row.context) is BindingContext and row.context == expected_context,
                 'FIRM_FISCAL_CONTEXT_MISMATCH')
        _require(type(row.province) is str and row.province == province,
                 'FIRM_FISCAL_PROVINCE_ORDER_MISMATCH')
        _require(type(row.units) is HouseholdFiscalUnits and row.units == expected_units,
                 'FIRM_FISCAL_UNIT_IDS_MISMATCH')
        _require(row.corptax_semantics == ADJUSTED_CORPTAX, 'EXISTING_ADJUSTED_CORPTAX_REQUIRED')
        _require(row.investment_timing == INVESTMENT_TIMING, 'FIRM_FISCAL_TIMING_MISMATCH')
        wage = _number(row.gross_firm_wage)
        _require(wage == payroll.entries[index].gross_firm_wage,
                 'PAYROLL_CURRENT_FIRM_WAGE_MISMATCH')
        corptax, investment, rate = map(_number, (row.corptax, row.gov_inv, row.ra))
        income = investment * rate
        wage_tax = payroll.entries[index].wage_tax
        h = household.entries[index]
        govinc = corptax + wage_tax + h.provincial_asset_gap_revenue + income - h.provincial_transfer_total
        _require(isfinite(income) and isfinite(govinc), 'PROVINCIAL_FISCAL_OVERFLOW')
        entries.append(ProvincialFiscalEntry(province, wage, corptax, wage_tax,
                        h.provincial_asset_gap_revenue, income, h.provincial_transfer_total, govinc))
    total = sum(e.Govinc for e in entries)
    _require(isfinite(total), 'PROVINCIAL_FISCAL_OVERFLOW')
    return ProvincialFiscalLedger(expected_context, expected_units, tuple(entries), total)
