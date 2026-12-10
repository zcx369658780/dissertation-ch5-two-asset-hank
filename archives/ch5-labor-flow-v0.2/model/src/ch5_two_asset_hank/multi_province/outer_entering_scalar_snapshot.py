"""Compose scalar startup candidates over an explicit saved annual base panel."""
from dataclasses import dataclass, field

from .outer_payroll_tax import _number, _require
from .outer_provincial_input_transport import _bytes, _canonical, _json, _sha, _text
from .province_contracts import PROVINCE_ORDER


NUMERIC_FIELDS = (
    'GovInv', 'Kt_prev', 'Lt_prev', 'N', 'Tt', 'Yt', 'Yt0', 'Zt', 'Zt_1',
    'alpha', 'corptau', 'inter_prv_ratio', 'p', 'pit', 'pit_1', 'ra', 'rah',
    'ramax', 'ramin', 'rb', 'rb_gap', 'rk', 'tau', 'w', 'wjt', 'wjtmax', 'wjtmin',
)
FLAGS = ('runtime_admitted', 'scientific_acceptance', 'independent_scientific_acceptance',
         'Results', 'REAL_GE', 'model_activation')


@dataclass(frozen=True, init=False)
class PreparedEnteringScalarSnapshot:
    year: int
    snapshot: bytes
    base_panel_sha256: str
    source_reference: str
    missing_by_province: tuple
    scope: str = field(default='SUPPLIED_ENTERING_SCALAR_CANDIDATE', init=False)
    runtime_admitted: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    independent_scientific_acceptance: bool = field(default=False, init=False)
    Results: bool = field(default=False, init=False)
    REAL_GE: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)

    def __init__(self, *args, **kwargs):
        raise ValueError('ENTERING_SCALAR_PREPARATION_ENTRY_REQUIRED')

    @property
    def scalar_fields_complete(self):
        return all(not missing for _, missing in self.missing_by_province)

    @property
    def snapshot_sha256(self):
        return _sha(self.snapshot)


def prepare_entering_scalar_snapshot(base_panel, supplied_rows, *, year, source_reference):
    """Fill explicit missing fields, retaining the supplied base's selected values.

    Source and scientific adoption are caller-owned declarations. Completeness
    describes the scalar field panel. The result retains closed runtime flags.
    """
    _text(source_reference)
    _require(type(year) is int and year > 0, 'EXPLICIT_CALENDAR_YEAR_REQUIRED')
    base = _json(_bytes(base_panel))
    _require(type(base) is dict and type(base.get('year')) is int and base['year'] == year,
             'ENTERING_SCALAR_YEAR_MISMATCH')
    _require(all(base.get(name) is False for name in FLAGS), 'BASE_PANEL_QUALIFICATION_MISMATCH')
    rows = base.get('states')
    _require(type(rows) is list and len(rows) == len(PROVINCE_ORDER), 'BASE_SCALAR_PANEL_REQUIRED')
    _require(type(supplied_rows) is tuple and len(supplied_rows) == len(PROVINCE_ORDER),
             'COMPLETE_SUPPLIED_PROVINCE_AXIS_REQUIRED')
    prepared, gaps = [], []
    allowed = set(NUMERIC_FIELDS) | {'name', 'AtTax'}
    for name, row, supplied in zip(PROVINCE_ORDER, rows, supplied_rows):
        _require(type(row) is dict and type(supplied) is dict and row.get('name') == supplied.get('name') == name,
                 'ENTERING_SCALAR_PROVINCE_ORDER_MISMATCH')
        _require(set(row) <= allowed and set(supplied) <= allowed, 'UNKNOWN_ENTERING_SCALAR_FIELD')
        merged = dict(row)
        for key, value in supplied.items():
            _require(row.get(key) is None or row[key] == value, 'SELECTED_BASELINE_VALUE_CONFLICT')
            merged[key] = value
        _require(merged.get('AtTax') is None, 'CURRENT_HOUSEHOLD_ATTAX_SUPPLIED_BY_LATER_STAGE')
        for key in NUMERIC_FIELDS:
            value = merged.get(key)
            merged[key] = None if value is None else _number(value)
        for key in ('N', 'Yt0', 'Zt'):
            _require(merged[key] is None or merged[key] > 0, 'POSITIVE_BASELINE_LEVEL_REQUIRED')
        for key in ('p', 'inter_prv_ratio'):
            _require(merged[key] is None or 0 <= merged[key] <= 1, 'BASELINE_SHARE_OUTSIDE_UNIT_INTERVAL')
        _require(merged['alpha'] is None or 0 < merged['alpha'] < 1, 'VALID_FIRM_ALPHA_REQUIRED')
        _require(merged['GovInv'] is None or merged['GovInv'] >= 0, 'NONNEGATIVE_GOVERNMENT_CAPITAL_REQUIRED')
        for lower, upper in (('ramin', 'ramax'), ('wjtmin', 'wjtmax')):
            _require(merged[lower] is None or merged[upper] is None or merged[lower] <= merged[upper],
                     'SOURCE_CLIPPING_BOUND_ORDER_MISMATCH')
        gaps.append((name, tuple(key for key in NUMERIC_FIELDS if merged[key] is None)))
        prepared.append(merged)
    snapshot = _bytes(_canonical(prepared))
    result = object.__new__(PreparedEnteringScalarSnapshot)
    values = dict(year=year, snapshot=snapshot, base_panel_sha256=_sha(base_panel),
                  source_reference=source_reference, missing_by_province=tuple(gaps),
                  scope='SUPPLIED_ENTERING_SCALAR_CANDIDATE', **dict.fromkeys(FLAGS, False))
    for key, value in values.items():
        object.__setattr__(result, key, value)
    return result
