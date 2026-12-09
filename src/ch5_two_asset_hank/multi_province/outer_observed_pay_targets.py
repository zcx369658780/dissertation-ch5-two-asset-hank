"""Annual gross pay targets and supplied worksite payroll diagnostics only.

The Owner fixed model time to years. Money/mass scales remain explicit data.
No effective-labor coefficient is inferred from annual pay, no H/p/z is added,
and no wage producer, household solver, initializer or original aggregate runs.
"""
from dataclasses import dataclass, field
from math import isfinite
import re

from .outer_observed_wage_units import (
    AnnualWageObservation, PROVINCE_ORDER, SCOPES,
    _positive, _real, _require, _text,
)

LABOR_SEMANTICS = 'A1_SCALED_EFFECTIVE_LABOR_SAME_STATISTICAL_SCOPE'
WORKER_BASIS = 'ANNUAL_AVERAGE_WORKPLACE_WORKERS_SAME_STATISTICAL_SCOPE_PERSONS'
SCOPE = 'SUPPLIED_GROSS_PAY_ACCOUNTING_NOT_HA_INPUT_OR_SCIENTIFIC_ACCEPTANCE'


def _digest(value):
    _require(type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None,
             'EXPLICIT_SNAPSHOT_DIGEST_REQUIRED')
    return value


def _nonnegative(value):
    value = _real(value)
    _require(value >= 0, 'FINITE_NONNEGATIVE_PAY_OR_LABOR_REQUIRED')
    return value


def _computed(value):
    _require(isfinite(value) and value >= 0, 'PAY_ACCOUNTING_OVERFLOW_OR_INVALID_RESULT')
    return value


@dataclass(frozen=True)
class AnnualPayScale:
    yuan_per_model_money_unit: float
    persons_per_model_mass_unit: float
    basis_reference: str
    model_time_unit: str = field(default='year', init=False)

    def __post_init__(self):
        for name in ('yuan_per_model_money_unit', 'persons_per_model_mass_unit'):
            object.__setattr__(self, name, _positive(getattr(self, name)))
        _text(self.basis_reference)


@dataclass(frozen=True)
class GrossPayTarget:
    observation: AnnualWageObservation
    scale: AnnualPayScale
    model_time_unit: str = field(default='year', init=False)
    scope: str = field(default=SCOPE, init=False)
    producer_invocation_verified: bool = field(default=False, init=False)
    consumer_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)

    def __post_init__(self):
        _require(type(self.observation) is AnnualWageObservation and type(self.scale) is AnnualPayScale,
                 'EXACT_ANNUAL_OBSERVATION_AND_PAY_SCALE_REQUIRED')
        _positive(self.model_income_per_worker_year)
        _positive(self.model_income_per_mass_unit_year)

    @property
    def model_income_per_worker_year(self):
        return self.observation.annual_gross_yuan_per_worker / self.scale.yuan_per_model_money_unit

    @property
    def model_income_per_mass_unit_year(self):
        return self.model_income_per_worker_year * self.scale.persons_per_model_mass_unit


def prepare_gross_pay_target(observation, scale):
    """Convert income units without choosing effective labor or a wage price."""
    return GrossPayTarget(observation, scale)


@dataclass(frozen=True)
class SuppliedWorksitePay:
    province: str
    year: int
    statistical_scope: str
    snapshot_sha256: str
    gross_firm_wage: float
    effective_labor_model_units: float
    worker_count_persons: float
    scale: AnnualPayScale
    wage_source_reference: str
    labor_source_reference: str
    worker_source_reference: str
    coverage_reference: str
    labor_semantics: str = LABOR_SEMANTICS
    worker_count_basis: str = WORKER_BASIS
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
        object.__setattr__(self, 'worker_count_persons', _positive(self.worker_count_persons))
        for name in ('wage_source_reference', 'labor_source_reference', 'worker_source_reference', 'coverage_reference'):
            _text(getattr(self, name))
        _require(self.labor_semantics == LABOR_SEMANTICS, 'ALREADY_SCALED_MATCHED_SCOPE_EFFECTIVE_LABOR_REQUIRED')
        _require(self.worker_count_basis == WORKER_BASIS, 'MATCHED_SCOPE_ANNUAL_AVERAGE_WORKPLACE_WORKERS_REQUIRED')
        _require(self.price_phase == 'entering', 'SAME_ENTERING_PRICE_AND_LABOR_SNAPSHOT_REQUIRED')
        _require(self.pay_treatment == 'gross_before_tax_and_migration', 'GROSS_SURVEY_PAY_REQUIRED')


@dataclass(frozen=True)
class WorksitePayComparison:
    target: GrossPayTarget
    supplied: SuppliedWorksitePay
    expected_snapshot_sha256: str
    scope: str = field(default=SCOPE, init=False)
    producer_invocation_verified: bool = field(default=False, init=False)
    consumer_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)

    def __post_init__(self):
        _require(type(self.target) is GrossPayTarget and type(self.supplied) is SuppliedWorksitePay,
                 'EXACT_PAY_TARGET_AND_SUPPLIED_WORKSITE_PAY_REQUIRED')
        obs, row = self.target.observation, self.supplied
        _require((obs.province, obs.year, obs.statistical_scope) ==
                 (row.province, row.year, row.statistical_scope), 'PAY_TARGET_POPULATION_IDENTITY_MISMATCH')
        _require(self.target.scale == row.scale, 'PAY_SCALE_CONTEXT_MISMATCH')
        _require(_digest(self.expected_snapshot_sha256) == row.snapshot_sha256, 'PAY_SNAPSHOT_MISMATCH')
        _computed(self.gross_payroll_model_money)
        _computed(self.predicted_annual_yuan_per_worker)
        _computed(self.effective_labor_index_per_worker)
        _require(isfinite(self.annual_pay_gap_yuan) and isfinite(self.relative_pay_gap), 'PAY_GAP_OVERFLOW')

    @property
    def gross_payroll_model_money(self):
        return self.supplied.gross_firm_wage * self.supplied.effective_labor_model_units

    @property
    def predicted_annual_yuan_per_worker(self):
        row = self.supplied
        return (self.gross_payroll_model_money / row.worker_count_persons) * row.scale.yuan_per_model_money_unit

    @property
    def effective_labor_index_per_worker(self):
        row = self.supplied
        return (row.effective_labor_model_units / row.worker_count_persons) * row.scale.persons_per_model_mass_unit

    @property
    def annual_pay_gap_yuan(self):
        return self.predicted_annual_yuan_per_worker - self.target.observation.annual_gross_yuan_per_worker

    @property
    def relative_pay_gap(self):
        return self.annual_pay_gap_yuan / self.target.observation.annual_gross_yuan_per_worker


def compare_worksite_pay(target, supplied, *, expected_snapshot_sha256):
    """Gross annual CNY pay = CNY/money * entering gross wage * A1 labor / workers.

    A1 labor is already scaled, effective, and matched to the survey population.
    The denominator is its annual-average workplace worker count in persons,
    not year-end employment, residents or an inferred pH. Supplied references
    do not verify the producer or coverage.
    No tax/migration deduction, new z factor, acceptance threshold or wage update.
    """
    return WorksitePayComparison(target, supplied, expected_snapshot_sha256)
