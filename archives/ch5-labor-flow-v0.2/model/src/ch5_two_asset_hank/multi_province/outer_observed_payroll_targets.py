"""Annual gross payroll references and supplied same-group labor accounting."""
from dataclasses import dataclass, field
from math import isfinite
import re

from .outer_observed_pay_targets import (
    AnnualPayScale, LABOR_SEMANTICS, _computed, _digest, _nonnegative,
)
from .outer_observed_wage_units import (
    PROVINCE_ORDER, SCOPES, _positive, _require, _text,
)


SCOPE = 'SUPPLIED_GROSS_PAYROLL_ACCOUNTING'


@dataclass(frozen=True)
class AnnualPayrollTarget:
    province: str
    year: int
    statistical_scope: str
    annual_gross_yuan_total: float
    source_sha256: str
    source_locator: str
    scale: AnnualPayScale
    model_time_unit: str = field(default='year', init=False)
    consumer_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)

    def __post_init__(self):
        _require(self.province in PROVINCE_ORDER, 'CANONICAL_PROVINCE_REQUIRED')
        _require(type(self.year) is int and self.year > 0, 'EXPLICIT_CALENDAR_YEAR_REQUIRED')
        _require(self.statistical_scope in SCOPES, 'EXPLICIT_STATISTICAL_SCOPE_REQUIRED')
        _require(type(self.scale) is AnnualPayScale, 'EXACT_PAY_SCALE_REQUIRED')
        object.__setattr__(self, 'annual_gross_yuan_total', _positive(self.annual_gross_yuan_total))
        _require(type(self.source_sha256) is str and re.fullmatch('[0-9a-f]{64}', self.source_sha256),
                 'SOURCE_DIGEST_REQUIRED')
        _text(self.source_locator)
        _positive(self.model_payroll_money_per_year)

    @property
    def model_payroll_money_per_year(self):
        return self.annual_gross_yuan_total / self.scale.yuan_per_model_money_unit


@dataclass(frozen=True)
class SuppliedWorksitePayroll:
    province: str
    year: int
    statistical_scope: str
    snapshot_sha256: str
    gross_firm_wage: float
    effective_labor_model_units: float
    scale: AnnualPayScale
    wage_source_reference: str
    labor_source_reference: str
    coverage_reference: str
    labor_semantics: str = LABOR_SEMANTICS
    price_phase: str = 'entering'
    pay_treatment: str = 'gross_before_tax_and_migration'

    def __post_init__(self):
        _require(self.province in PROVINCE_ORDER, 'CANONICAL_WORKSITE_PROVINCE_REQUIRED')
        _require(type(self.year) is int and self.year > 0, 'EXPLICIT_CALENDAR_YEAR_REQUIRED')
        _require(self.statistical_scope in SCOPES, 'EXPLICIT_STATISTICAL_SCOPE_REQUIRED')
        _digest(self.snapshot_sha256)
        _require(type(self.scale) is AnnualPayScale, 'EXACT_PAY_SCALE_REQUIRED')
        object.__setattr__(self, 'gross_firm_wage', _nonnegative(self.gross_firm_wage))
        object.__setattr__(self, 'effective_labor_model_units', _nonnegative(self.effective_labor_model_units))
        for name in ('wage_source_reference', 'labor_source_reference', 'coverage_reference'):
            _text(getattr(self, name))
        _require(self.labor_semantics == LABOR_SEMANTICS, 'ALREADY_SCALED_MATCHED_SCOPE_EFFECTIVE_LABOR_REQUIRED')
        _require(self.price_phase == 'entering', 'SAME_ENTERING_PRICE_AND_LABOR_SNAPSHOT_REQUIRED')
        _require(self.pay_treatment == 'gross_before_tax_and_migration', 'GROSS_SURVEY_PAY_REQUIRED')


@dataclass(frozen=True)
class WorksitePayrollComparison:
    target: AnnualPayrollTarget
    supplied: SuppliedWorksitePayroll
    expected_snapshot_sha256: str
    scope: str = field(default=SCOPE, init=False)
    producer_invocation_verified: bool = field(default=False, init=False)
    consumer_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    independent_scientific_acceptance: bool = field(default=False, init=False)
    Results: bool = field(default=False, init=False)
    REAL_GE: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)

    def __post_init__(self):
        _require(type(self.target) is AnnualPayrollTarget and type(self.supplied) is SuppliedWorksitePayroll,
                 'EXACT_PAYROLL_TARGET_AND_SUPPLIED_WORKSITE_PAYROLL_REQUIRED')
        target, row = self.target, self.supplied
        _require((target.province, target.year, target.statistical_scope) ==
                 (row.province, row.year, row.statistical_scope), 'PAY_TARGET_POPULATION_IDENTITY_MISMATCH')
        _require(target.scale == row.scale, 'PAY_SCALE_CONTEXT_MISMATCH')
        _require(_digest(self.expected_snapshot_sha256) == row.snapshot_sha256, 'PAY_SNAPSHOT_MISMATCH')
        model_payroll = _computed(self.gross_payroll_model_money)
        _require(model_payroll > 0 or row.gross_firm_wage == 0 or row.effective_labor_model_units == 0,
                 'PAYROLL_PRODUCT_UNDERFLOW')
        yuan_payroll = _computed(self.predicted_annual_payroll_yuan)
        _require(yuan_payroll > 0 or model_payroll == 0, 'PAYROLL_CURRENCY_UNDERFLOW')
        _require(isfinite(self.annual_payroll_gap_yuan) and isfinite(self.relative_payroll_gap),
                 'PAYROLL_GAP_OVERFLOW')

    @property
    def gross_payroll_model_money(self):
        return self.supplied.gross_firm_wage * self.supplied.effective_labor_model_units

    @property
    def predicted_annual_payroll_yuan(self):
        return self.gross_payroll_model_money * self.supplied.scale.yuan_per_model_money_unit

    @property
    def annual_payroll_gap_yuan(self):
        return self.predicted_annual_payroll_yuan - self.target.annual_gross_yuan_total

    @property
    def relative_payroll_gap(self):
        return self.annual_payroll_gap_yuan / self.target.annual_gross_yuan_total


def compare_worksite_payroll(target, supplied, *, expected_snapshot_sha256):
    """Compare annual gross CNY payroll with entering wage times supplied A1 labor.

    Labor is already scaled and matched to the survey group. Snapshot and
    source references are caller declarations. The result records accounting
    differences while retaining producer and scientific acceptance as false.
    """
    return WorksitePayrollComparison(target, supplied, expected_snapshot_sha256)
