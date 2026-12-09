"""Prepare supplied annual GDP/H/p references for the outer-state field names."""
from dataclasses import dataclass, field
from fractions import Fraction
from types import MappingProxyType

from .outer_payroll_tax import _number, _require
from .province_contracts import PROVINCE_ORDER


@dataclass(frozen=True)
class ProvincialBaselineTarget:
    province: str
    year: int
    output_model_money_per_year: Fraction
    resident_h: Fraction
    employment_ratio_p: Fraction
    employment_e: Fraction

    def __post_init__(self):
        _require(self.province in PROVINCE_ORDER, 'CANONICAL_PROVINCE_REQUIRED')
        _require(type(self.year) is int and self.year > 0, 'EXPLICIT_CALENDAR_YEAR_REQUIRED')
        for value in (self.output_model_money_per_year, self.resident_h,
                      self.employment_ratio_p, self.employment_e):
            _require(type(value) is Fraction, 'EXACT_BASELINE_FRACTION_REQUIRED')
            projected = _number(value)
            _require(value == 0 or projected != 0, 'BASELINE_FLOAT_PROJECTION_UNDERFLOW')
        _require(self.output_model_money_per_year > 0 and self.resident_h > 0,
                 'POSITIVE_OUTPUT_AND_RESIDENT_H_REQUIRED')
        _require(0 <= self.employment_ratio_p <= 1 and self.employment_e >= 0,
                 'VALID_EMPLOYMENT_RATIO_AND_MASS_REQUIRED')
        _require(self.employment_ratio_p * self.resident_h == self.employment_e,
                 'EXACT_P_H_E_IDENTITY_REQUIRED')


@dataclass(frozen=True)
class PreparedBaselineTargets:
    targets: tuple[ProvincialBaselineTarget, ...]
    year: int
    source_reference: str
    scope: str = field(default='SUPPLIED_ANNUAL_BASELINE_REFERENCE_FIELDS', init=False)
    yuan_per_model_money_unit: int = field(default=100000, init=False)
    persons_per_h_unit: int = field(default=100, init=False)
    model_period: str = field(default='year', init=False)
    runtime_admitted: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    independent_scientific_acceptance: bool = field(default=False, init=False)
    Results: bool = field(default=False, init=False)
    REAL_GE: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)

    def __post_init__(self):
        targets = tuple(self.targets)
        _require(type(self.year) is int and self.year > 0, 'EXPLICIT_CALENDAR_YEAR_REQUIRED')
        _require(type(self.source_reference) is str and bool(self.source_reference.strip()),
                 'BASELINE_SOURCE_REFERENCE_REQUIRED')
        _require(all(type(row) is ProvincialBaselineTarget for row in targets),
                 'EXACT_PROVINCIAL_BASELINE_TARGET_REQUIRED')
        _require(tuple(row.province for row in targets) == PROVINCE_ORDER,
                 'CANONICAL_BASELINE_PROVINCE_ORDER_REQUIRED')
        _require(all(row.year == self.year for row in targets), 'BASELINE_YEAR_MISMATCH')
        object.__setattr__(self, 'targets', targets)

    @property
    def state_fields(self):
        """Project resident H into the existing snapshot's N field."""
        return tuple(MappingProxyType(dict(
            name=row.province, Yt0=float(row.output_model_money_per_year),
            N=float(row.resident_h), p=float(row.employment_ratio_p),
        )) for row in self.targets)


def prepare_adopted_baseline_targets(targets, *, year, source_reference):
    """Bind supplied adopted references to one canonical annual panel.

    Caller-owned source and adoption checks precede this entry. Exact inputs
    remain attached to the prepared panel alongside float field projections.
    """
    return PreparedBaselineTargets(tuple(targets), year, source_reference)
