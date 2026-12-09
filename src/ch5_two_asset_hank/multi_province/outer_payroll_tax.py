"""Owner-adopted worksite payroll tax, separate from the unresolved fiscal total.

Only supplied destination data are accounted for. Context and semantic checks
validate declarations, not observed producer execution or physical unit bridges.
No firm, wage, labor, household or solver function is imported or called.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from numbers import Real

from .temp31_binding_skeleton import BindingContext

CURRENT_GROSS_WAGE = 'CURRENT_FIRM_OUTPUT_GROSS_WJT_AFTER_ORIGINAL_CLIPPING'
A1_AGGREGATED_LABOR = 'A1_DESTINATION_LABOR_ALREADY_SCALED_BY_P_H'
SCOPE = 'SUPPLIED_PAYROLL_ACCOUNTING_NOT_PRODUCER_VERIFICATION_OR_FULL_FISCAL_CLOSURE'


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
class DestinationPayrollInput:
    context: BindingContext
    destination: str
    tax_rate: float
    gross_firm_wage: float
    a1_aggregated_labor: float
    wage_semantics: str = CURRENT_GROSS_WAGE
    labor_semantics: str = A1_AGGREGATED_LABOR


@dataclass(frozen=True)
class DestinationPayrollEntry:
    destination: str
    tax_rate: float
    gross_firm_wage: float
    a1_aggregated_labor: float
    gross_payroll: float
    wage_tax: float
    legacy_labor_times_tax: float


@dataclass(frozen=True)
class PayrollTaxLedger:
    context: BindingContext
    entries: tuple[DestinationPayrollEntry, ...]
    total_gross_payroll: float
    total_wage_tax: float
    scope: str = field(default=SCOPE, init=False)
    producer_execution_verified: bool = field(default=False, init=False)
    full_fiscal_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)


def account_worksite_payroll_tax(
    expected_context: BindingContext,
    destination_inputs: tuple[DestinationPayrollInput, ...],
) -> PayrollTaxLedger:
    """Account tau[j] * firm_wjt_out[j] * L_A1[j], once, in destination order.

    ``entering_iteration`` labels this outer iteration, not an economic period.
    Wages must be declared as this iteration's post-clipping firm outputs, also
    used to form the next composite wage. Labor already includes p*H; no H, p,
    E, z, sigma, net household wage, transfer or asset-tax argument is accepted.
    The legacy L*tau column is historical comparison, not an extra tax charge.
    Scalar domains here do not certify feasibility of an upstream model call.
    """
    _require(type(expected_context) is BindingContext, 'EXACT_BINDING_CONTEXT_REQUIRED')
    expected_context.__post_init__()
    _require(type(destination_inputs) is tuple
             and len(destination_inputs) == len(expected_context.province_order),
             'COMPLETE_DESTINATION_TUPLE_REQUIRED')
    entries = []
    for destination, row in zip(expected_context.province_order, destination_inputs):
        _require(type(row) is DestinationPayrollInput, 'EXACT_PAYROLL_INPUT_REQUIRED')
        _require(type(row.context) is BindingContext, 'EXACT_BINDING_CONTEXT_REQUIRED')
        row.context.__post_init__()
        _require(row.context == expected_context, 'PAYROLL_CONTEXT_MISMATCH')
        _require(type(row.destination) is str and row.destination == destination,
                 'PAYROLL_DESTINATION_ORDER_MISMATCH')
        _require(row.wage_semantics == CURRENT_GROSS_WAGE, 'CURRENT_GROSS_FIRM_WAGE_REQUIRED')
        _require(row.labor_semantics == A1_AGGREGATED_LABOR, 'A1_AGGREGATED_LABOR_REQUIRED')
        tax, wage, labor = map(_number, (row.tax_rate, row.gross_firm_wage,
                                       row.a1_aggregated_labor))
        _require(0.0 <= tax <= 1.0, 'PROPORTIONAL_TAX_RATE_REQUIRED')
        _require(wage >= 0.0 and labor >= 0.0, 'NONNEGATIVE_WAGE_AND_LABOR_REQUIRED')
        payroll = wage * labor
        amount = tax * payroll
        legacy = tax * labor
        _require(all(isfinite(x) for x in (payroll, amount, legacy)), 'PAYROLL_OVERFLOW')
        entries.append(DestinationPayrollEntry(destination, tax, wage, labor,
                                               payroll, amount, legacy))
    total_payroll = sum(row.gross_payroll for row in entries)
    total_tax = sum(row.wage_tax for row in entries)
    _require(isfinite(total_payroll) and isfinite(total_tax), 'PAYROLL_OVERFLOW')
    return PayrollTaxLedger(expected_context, tuple(entries), total_payroll, total_tax)
