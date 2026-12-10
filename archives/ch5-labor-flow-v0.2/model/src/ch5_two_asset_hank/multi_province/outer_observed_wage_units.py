"""Observed annual pay -> gross wage references for the existing wage producer.

No scientific producer is imported or called. Time, money and effective-labor
units are explicit inputs; none is calibrated here. Destination tax/migration
remain arguments of the original wage formula, never deducted in this module.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from numbers import Real
import re

from .province_contracts import PROVINCE_ORDER

SCOPES = ('urban_nonprivate', 'urban_private')


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _real(value):
    _require(isinstance(value, Real) and not isinstance(value, bool), 'FINITE_REAL_REQUIRED')
    try:
        value = float(value)
    except (ValueError, OverflowError) as error:
        raise ValueError('FINITE_REAL_REQUIRED') from error
    _require(isfinite(value), 'FINITE_REAL_REQUIRED')
    return value


def _positive(value):
    value = _real(value)
    _require(value > 0, 'POSITIVE_UNIT_OR_WAGE_REQUIRED')
    return value


def _text(value):
    _require(type(value) is str and bool(value.strip()), 'EXPLICIT_REFERENCE_REQUIRED')
    return value


@dataclass(frozen=True)
class AnnualWageObservation:
    province: str
    year: int
    statistical_scope: str
    annual_gross_yuan_per_worker: float
    source_sha256: str
    source_locator: str

    def __post_init__(self):
        _require(self.province in PROVINCE_ORDER, 'CANONICAL_PROVINCE_REQUIRED')
        _require(type(self.year) is int and self.year > 0, 'EXPLICIT_CALENDAR_YEAR_REQUIRED')
        _require(self.statistical_scope in SCOPES, 'EXPLICIT_STATISTICAL_SCOPE_REQUIRED')
        object.__setattr__(self, 'annual_gross_yuan_per_worker', _positive(self.annual_gross_yuan_per_worker))
        _require(type(self.source_sha256) is str and re.fullmatch('[0-9a-f]{64}', self.source_sha256), 'SOURCE_DIGEST_REQUIRED')
        _text(self.source_locator)


@dataclass(frozen=True)
class WageUnitBridge:
    model_periods_per_year: float
    yuan_per_model_money_unit: float
    effective_labor_units_per_worker_period: float
    decision_reference: str

    def __post_init__(self):
        for name in ('model_periods_per_year', 'yuan_per_model_money_unit', 'effective_labor_units_per_worker_period'):
            object.__setattr__(self, name, _positive(getattr(self, name)))
        _text(self.decision_reference)


@dataclass(frozen=True)
class GrossWageBenchmark:
    observation: AnnualWageObservation
    units: WageUnitBridge
    gross_model_wage: float
    tax_treatment: str = field(default='GROSS_TAX_NOT_APPLIED', init=False)

    def __post_init__(self):
        _require(type(self.observation) is AnnualWageObservation and type(self.units) is WageUnitBridge,
                 'EXACT_OBSERVATION_AND_UNITS_REQUIRED')
        denominator = self.units.model_periods_per_year * self.units.yuan_per_model_money_unit * self.units.effective_labor_units_per_worker_period
        _require(isfinite(denominator) and denominator > 0, 'UNIT_PRODUCT_OVERFLOW_OR_UNDERFLOW')
        expected = _positive(self.observation.annual_gross_yuan_per_worker / denominator)
        _require(_positive(self.gross_model_wage) == expected, 'GROSS_WAGE_UNIT_IDENTITY_MISMATCH')
        object.__setattr__(self, 'gross_model_wage', expected)


def convert_observed_annual_wage(observation, units):
    """W_gross = annual CNY pay / (periods/year * CNY/money * labor/worker/period).

    The supplied labor quantity already includes its declared hours/efficiency
    treatment. No extra z, population, tax, sampling weight or averaging is used.
    """
    _require(type(observation) is AnnualWageObservation and type(units) is WageUnitBridge,
             'EXACT_OBSERVATION_AND_UNITS_REQUIRED')
    denominator = units.model_periods_per_year * units.yuan_per_model_money_unit * units.effective_labor_units_per_worker_period
    _require(isfinite(denominator) and denominator > 0, 'UNIT_PRODUCT_OVERFLOW_OR_UNDERFLOW')
    return GrossWageBenchmark(observation, units, _positive(observation.annual_gross_yuan_per_worker / denominator))


def _vector(values, count):
    try:
        result = tuple(_real(v) for v in values)
    except TypeError as error:
        raise ValueError('NUMERIC_VECTOR_REQUIRED') from error
    _require(len(result) == count, 'PROVINCE_VECTOR_SHAPE')
    return result


def _matrix(values, count):
    try:
        result = tuple(_vector(row, count) for row in values)
    except TypeError as error:
        raise ValueError('DESTINATION_ORIGIN_MATRIX_REQUIRED') from error
    _require(len(result) == count, 'DESTINATION_ORIGIN_MATRIX_SHAPE')
    return result


@dataclass(frozen=True)
class ObservedWageProducerArguments:
    benchmarks: tuple[GrossWageBenchmark, ...]
    destination_taxes: tuple[float, ...]
    phi_mat: tuple[tuple[float, ...], ...]
    sigmau_mat: tuple[tuple[float, ...], ...]
    phi_l: float
    alphal: float
    context_reference: str
    scope: str = field(default='OBSERVED_GROSS_REFERENCE_ARGUMENTS_NOT_HA_INPUT_OR_RUN_GRANT', init=False)
    producer_invocation_verified: bool = field(default=False, init=False)
    consumer_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)

    def as_kwargs(self):
        """Data arguments for wage.composite_household_wages, without invoking it."""
        return dict(provinces=tuple(dict(name=p, tau=t) for p, t in zip(PROVINCE_ORDER, self.destination_taxes)),
                    firm_wages=tuple(r.gross_model_wage for r in self.benchmarks),
                    phi_mat=self.phi_mat, sigmau_mat=self.sigmau_mat,
                    phi_l=self.phi_l, alphal=self.alphal)


def prepare_existing_wage_arguments(benchmarks, *, expected_year, expected_scope,
                                    destination_taxes, phi_mat, sigmau_mat,
                                    phi_l, alphal, context_reference):
    """Keep scope/year/axis explicit and preserve the original producer's domain.

    Private/nonprivate reference batches remain separate. This preparation does
    not establish sample representativeness, source adoption or execution rights.
    """
    try:
        rows = tuple(benchmarks)
    except TypeError as error:
        raise ValueError('GROSS_BENCHMARK_BATCH_REQUIRED') from error
    _require(len(rows) == len(PROVINCE_ORDER) and all(type(r) is GrossWageBenchmark for r in rows), 'COMPLETE_31_BENCHMARKS_REQUIRED')
    _require(tuple(r.observation.province for r in rows) == PROVINCE_ORDER, 'CANONICAL_PROVINCE_ORDER_REQUIRED')
    _require(type(expected_year) is int and expected_year > 0 and expected_scope in SCOPES, 'EXPLICIT_YEAR_AND_SCOPE_REQUIRED')
    _require(all(r.observation.year == expected_year and r.observation.statistical_scope == expected_scope for r in rows), 'WAGE_YEAR_OR_SCOPE_MIXED')
    first = rows[0].units
    _require(all((r.units.model_periods_per_year, r.units.yuan_per_model_money_unit, r.units.decision_reference)
                 == (first.model_periods_per_year, first.yuan_per_model_money_unit, first.decision_reference) for r in rows), 'COMMON_TIME_MONEY_AND_UNIT_DECISION_REQUIRED')
    count = len(rows)
    taxes = _vector(destination_taxes, count)
    phi = _matrix(phi_mat, count)
    sigma = _matrix(sigmau_mat, count)
    _require(all(v > 0 for row in phi for v in row), 'POSITIVE_PHI_REQUIRED')
    retention = tuple(1 - taxes[j] - sigma[j][i] for j in range(count) for i in range(count))
    _require(all(isfinite(v) and v >= 0 for v in retention), 'INVALID_ORIGINAL_WAGE_POWER_BASE')
    return ObservedWageProducerArguments(rows, taxes, phi, sigma, _positive(phi_l), _positive(alphal), _text(context_reference))
