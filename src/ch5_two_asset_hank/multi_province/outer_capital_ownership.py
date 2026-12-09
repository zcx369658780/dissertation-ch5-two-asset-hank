"""Owner-adopted domestic plus equal-outflow private capital and portfolio return.

Destination rows, household-origin columns. Government capital is a stock
added once AFTER private allocation. Liquid assets and employment p are absent.
The legacy MATLAB-literal capital_allocation module remains historical evidence.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import fsum, isfinite, ulp
from numbers import Real


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _number(value):
    _require(isinstance(value, Real) and not isinstance(value, bool), 'FINITE_CAPITAL_REAL_REQUIRED')
    try:
        result = float(value)
    except (ValueError, OverflowError) as error:
        raise ValueError('FINITE_CAPITAL_REAL_REQUIRED') from error
    _require(isfinite(result), 'FINITE_CAPITAL_REAL_REQUIRED')
    return result


def _vector(value, count):
    try:
        result = tuple(_number(v) for v in value)
    except TypeError as error:
        raise ValueError('CAPITAL_VECTOR_REQUIRED') from error
    _require(len(result) == count, 'CAPITAL_VECTOR_AXIS_MISMATCH')
    return result


@dataclass(frozen=True)
class CapitalOwnershipInputs:
    province_order: tuple[str, ...]
    household_at: tuple[float, ...]
    household_h: tuple[float, ...]
    inter_province_ratio: tuple[float, ...]
    entering_firm_ra: tuple[float, ...]
    government_capital: tuple[float, ...]

    def __post_init__(self):
        order = tuple(self.province_order)
        _require(len(order) >= 2 and all(type(x) is str and x.strip() for x in order)
                 and len(set(order)) == len(order), 'UNIQUE_CAPITAL_PROVINCE_AXIS_REQUIRED')
        object.__setattr__(self, 'province_order', order)
        for name in ('household_at', 'household_h', 'inter_province_ratio', 'entering_firm_ra', 'government_capital'):
            object.__setattr__(self, name, _vector(getattr(self, name), len(order)))
        _require(all(x >= 0 for x in self.household_at + self.government_capital)
                 and all(x > 0 for x in self.household_h), 'NONNEGATIVE_CAPITAL_AND_POSITIVE_H_REQUIRED')
        _require(all(0 <= x <= 1 for x in self.inter_province_ratio), 'CAPITAL_OUTFLOW_SHARE_OUTSIDE_UNIT_INTERVAL')


def _calculate(inputs):
    n = len(inputs.province_order)
    weights = tuple(tuple(1 - inputs.inter_province_ratio[i] if j == i
                          else inputs.inter_province_ratio[i] / (n - 1) for i in range(n)) for j in range(n))
    principal = tuple(_number(a * h) for a, h in zip(inputs.household_at, inputs.household_h))
    positions = tuple(tuple(_number(weights[j][i] * principal[i]) for i in range(n)) for j in range(n))
    private = tuple(_number(fsum(row)) for row in positions)
    total = tuple(_number(k + g) for k, g in zip(private, inputs.government_capital))
    rah = tuple(_number(fsum(weights[j][i] * inputs.entering_firm_ra[j] for j in range(n))) for i in range(n))
    income_origin = tuple(_number(a * r) for a, r in zip(principal, rah))
    income_destination = tuple(_number(k * r) for k, r in zip(private, inputs.entering_firm_ra))
    principal_gap = _number(fsum(private) - fsum(principal))
    income_gap = _number(fsum(income_origin) - fsum(income_destination))
    # Floating-point accounting guards only, never GE or calibration thresholds.
    principal_bound = _number(32 * n * n * ulp(fsum(principal)))
    income_scale = _number(fsum(abs(x) for x in income_origin + income_destination))
    income_bound = _number(32 * n * n * ulp(income_scale))
    _require(abs(principal_gap) <= principal_bound and abs(income_gap) <= income_bound,
             'CAPITAL_ACCOUNTING_IDENTITY_FAILED')
    return dict(weights_destination_origin=weights, positions_destination_origin=positions,
                private_assets_by_origin=principal, private_capital_by_destination=private,
                government_capital_by_destination=inputs.government_capital, total_capital_by_destination=total,
                household_rah_next=rah, private_income_by_origin=income_origin, private_income_by_destination=income_destination,
                principal_accounting_gap=principal_gap, income_accounting_gap=income_gap,
                principal_roundoff_bound=principal_bound, income_roundoff_bound=income_bound)


@dataclass(frozen=True, init=False)
class CapitalOwnershipLedger:
    inputs: CapitalOwnershipInputs
    weights_destination_origin: tuple
    positions_destination_origin: tuple
    private_assets_by_origin: tuple
    private_capital_by_destination: tuple
    government_capital_by_destination: tuple
    total_capital_by_destination: tuple
    household_rah_next: tuple
    private_income_by_origin: tuple
    private_income_by_destination: tuple
    principal_accounting_gap: float
    income_accounting_gap: float
    principal_roundoff_bound: float
    income_roundoff_bound: float
    scope: str = field(default='CORRECTED_PRIVATE_OWNERSHIP_ACCOUNT_NOT_MODEL_EXECUTION', init=False)
    runtime_admitted: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    Results: bool = field(default=False, init=False)
    REAL_GE: bool = field(default=False, init=False)

    def __init__(self, *args, **kwargs):
        raise ValueError('CAPITAL_OWNERSHIP_FACTORY_REQUIRED')

    def check(self):
        _require(type(self.inputs) is CapitalOwnershipInputs, 'EXACT_CAPITAL_OWNERSHIP_INPUTS_REQUIRED')
        checked = CapitalOwnershipInputs(**{name: getattr(self.inputs, name) for name in self.inputs.__dataclass_fields__})
        _require(checked == self.inputs, 'CAPITAL_OWNERSHIP_INPUT_CHANGED')
        expected = _calculate(self.inputs)
        _require(all(getattr(self, name) == value for name, value in expected.items()), 'CAPITAL_OWNERSHIP_LEDGER_CHANGED')
        _require(self.scope == 'CORRECTED_PRIVATE_OWNERSHIP_ACCOUNT_NOT_MODEL_EXECUTION'
                 and all(getattr(self, name) is False for name in ('runtime_admitted', 'scientific_acceptance', 'Results', 'REAL_GE')),
                 'CAPITAL_ACCOUNTING_IS_NOT_SCIENTIFIC_ACCEPTANCE')


def allocate_capital_ownership(inputs: CapitalOwnershipInputs) -> CapitalOwnershipLedger:
    """Preserve each origin's principal; use the SAME holdings for its return.

    rah_i = (1-q_i)*ra_i + q_i/(n-1)*sum(ra_j, j!=i), with entering
    firm returns. No destination q_j is applied a second time. Return timing
    remains capital-before-firms, as in the source outer-turn sequence.
    Portfolio income is before the unchanged HA-specific AtTax accounting;
    it does not replace the frozen a*r_a(a) household income calculation.
    """
    _require(type(inputs) is CapitalOwnershipInputs, 'EXACT_CAPITAL_OWNERSHIP_INPUTS_REQUIRED')
    try:
        values = _calculate(inputs)
    except OverflowError as error:
        raise ValueError('NONFINITE_DERIVED_CAPITAL_ACCOUNT') from error
    result = object.__new__(CapitalOwnershipLedger)
    for name, value in dict(inputs=inputs, **values, scope='CORRECTED_PRIVATE_OWNERSHIP_ACCOUNT_NOT_MODEL_EXECUTION',
                            runtime_admitted=False, scientific_acceptance=False, Results=False, REAL_GE=False).items():
        object.__setattr__(result, name, value)
    result.check()
    return result
