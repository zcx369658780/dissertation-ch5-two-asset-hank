"""Pure arithmetic diagnostics for explicitly declared synthetic inputs.

Cell tuples contain aligned C, g and Z values. Declaration states describe the
caller's mathematical assumptions. Result provenance retains those declarations.
"""

from dataclasses import dataclass, field, replace
from math import fsum, isfinite


@dataclass(frozen=True)
class DeclaredValue:
    value: object
    state: object
    origin_id: str
    record_id: str
    source: str


@dataclass(frozen=True)
class FinalCDiagnosticInputs:
    origin_id: str
    record_id: str
    case_kind: str
    labor_unit_id: str
    income_unit_id: str
    scale_unit_id: str
    declarations: tuple[tuple[str, DeclaredValue], ...]


@dataclass(frozen=True)
class AlignedCellTuples:
    consumption: tuple
    density: tuple
    ability: tuple
    shape: tuple[int, int, int]
    axis_order: tuple[str, str, str]
    linearization: str = field(default='C', init=False)


@dataclass(frozen=True)
class DiagnosticQuantity:
    value: float | None
    status: str
    unit: str
    reasons: tuple[str, ...]
    sources: tuple[str, ...]


@dataclass(frozen=True)
class FinalCDiagnosticReport:
    declared_inputs: FinalCDiagnosticInputs
    origin_id: str
    record_id: str
    unit_ids: tuple[str, str, str]
    quantities: tuple[tuple[str, DiagnosticQuantity], ...]
    runtime_admitted: bool = field(default=False, init=False)
    consumer_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    formal_ha_accepted: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)
    Results: bool = field(default=False, init=False)
    REAL_GE: bool = field(default=False, init=False)

    def __getitem__(self, name: str) -> DiagnosticQuantity:
        for label, quantity in self.quantities:
            if label == name:
                return quantity
        raise KeyError(name)


@dataclass(frozen=True)
class DeclaredRecordLink:
    name: str
    expected: DeclaredValue
    supplied: DeclaredValue


@dataclass(frozen=True)
class DeclaredLinkCheck:
    name: str
    status: str
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class FinalCBindingReport:
    original_inputs: FinalCDiagnosticInputs
    links: tuple[DeclaredRecordLink, ...]
    checks: tuple[DeclaredLinkCheck, ...]
    diagnostics: FinalCDiagnosticReport


_CONTRACTS = frozenset({
    'final_c', 'cell_alignment', 'measure_contract', 'foc_contract',
    'q_raw_contract', 'labor_comparison_contract', 'income_contract',
    'a1_column_contract', 'outer_contract',
})


_LINK_DEPENDENCIES = (
    ('consumer_manifest', ('final_c', 'foc_contract', 'alphac_H', 'q_raw_contract')),
    ('parameter_file', ('gamma_H', 'phi_H')),
    ('household_inputs', ('W_in', 'alphal_H')),
    ('grid', ('cell_alignment',)),
    ('final_policy', ('final_c',)),
    ('kernel_parameters', ('gamma_K', 'nu_K')),
    ('outer_prices', ('outer_contract', 'a1_column_contract')),
    ('population_scale', ('H', 'p')),
    ('income_units', ('income_contract',)),
    ('labor_units', ('q_raw_contract', 'labor_comparison_contract')),
)


def _immutable(value):
    if type(value) is tuple:
        return all(_immutable(item) for item in value)
    return value is None or type(value) in (str, bool, int, float)


def _number(value):
    if type(value) not in (int, float):
        raise ValueError('finite real scalar required')
    result = float(value)
    if not isfinite(result):
        raise ValueError('finite real scalar required')
    return result


def _positive(value):
    result = _number(value)
    if result <= 0:
        raise ValueError('positive scalar required')
    return result


def _nonnegative(value):
    result = _number(value)
    if result < 0:
        raise ValueError('nonnegative scalar required')
    return result


def _vector(value):
    if type(value) is not tuple or not value:
        raise ValueError('nonempty aligned cell tuple required')
    return tuple(_number(item) for item in value)


def _shape_3d(cells):
    if type(cells) is not tuple or not cells:
        raise ValueError('nonempty three-dimensional tuple required')
    first_slab = cells[0]
    if type(first_slab) is not tuple or not first_slab:
        raise ValueError('nonempty three-dimensional tuple required')
    first_row = first_slab[0]
    if type(first_row) is not tuple or not first_row:
        raise ValueError('nonempty three-dimensional tuple required')
    shape = (len(cells), len(first_slab), len(first_row))
    for slab in cells:
        if type(slab) is not tuple or len(slab) != shape[1]:
            raise ValueError('rectangular three-dimensional tuple required')
        for row in slab:
            if type(row) is not tuple or len(row) != shape[2]:
                raise ValueError('rectangular three-dimensional tuple required')
            _vector(row)
    return shape


def prepare_declared_cell_tuples(*, consumption, density, z, axis_order, case_kind):
    """Map declared synthetic (b,a,z) tuples with z varying fastest.

    Shape and coordinate metadata are retained with the aligned values. The
    caller supplies evidence declarations to the diagnostic evaluator.
    """
    if type(case_kind) is not str or case_kind != 'synthetic':
        raise ValueError('explicit synthetic case required')
    if (type(axis_order) is not tuple
            or any(type(axis) is not str for axis in axis_order)
            or axis_order != ('b', 'a', 'z')):
        raise ValueError('explicit (b,a,z) axis order required')
    shape = _shape_3d(consumption)
    if _shape_3d(density) != shape:
        raise ValueError('C and g shapes differ')
    _vector(z)
    if len(z) != shape[2]:
        raise ValueError('z length differs from the declared z axis')
    flat_c = tuple(value for slab in consumption for row in slab for value in row)
    flat_g = tuple(value for slab in density for row in slab for value in row)
    flat_z = tuple(value for _b in range(shape[0]) for _a in range(shape[1]) for value in z)
    return AlignedCellTuples(flat_c, flat_g, flat_z, shape, axis_order)


def _consumption_measure(values):
    consumption = tuple(_positive(c) for c in _vector(values['C']))
    density = tuple(_nonnegative(g) for g in _vector(values['g']))
    weight = _positive(values['cell_weight'])
    if len(consumption) != len(density):
        raise ValueError('C and g lengths differ')
    return consumption, density, weight


def _labor_from_consumption(values):
    consumption, density, weight = _consumption_measure(values)
    ability = tuple(_nonnegative(z) for z in _vector(values['Z']))
    if len(ability) != len(consumption):
        raise ValueError('Z and C lengths differ')
    wage = _nonnegative(values['W_in'])
    gamma = _positive(values['gamma_H'])
    curvature = _positive(values['phi_H'])
    consumption_weight = _positive(values['alphac_H'])
    labor_weight = _positive(values['alphal_H'])
    contributions = []
    for c, g, z in zip(consumption, density, ability):
        marginal_utility = consumption_weight * c ** (-gamma)
        labor = (marginal_utility * wage * z / labor_weight) ** (1 / curvature)
        contributions.append(z * labor * g * weight)
    return fsum(contributions)


def _moment(values):
    consumption, density, weight = _consumption_measure(values)
    gamma = _positive(values['gamma_K'])
    curvature = _positive(values['nu_K'])
    return fsum(c ** (-gamma / curvature) * g * weight
                for c, g in zip(consumption, density))


def _payroll(values):
    prices = _vector(values['v'])
    labor = tuple(_nonnegative(item) for item in _vector(values['L_A1']))
    if len(prices) != len(labor):
        raise ValueError('v and L_A1 lengths differ')
    return fsum(price * quantity for price, quantity in zip(prices, labor))


def _index(values):
    return (_nonnegative(values['p']) * values['M'] * _positive(values['alpha_l'])
            * _nonnegative(values['W']) ** (1 / _positive(values['nu_K'])))


def _income(values, labor_name):
    return (_nonnegative(values['H']) * _nonnegative(values['W_in'])
            * values[labor_name])


def _declarations(inputs):
    if (type(inputs) is not FinalCDiagnosticInputs
            or type(inputs.case_kind) is not str or inputs.case_kind != 'synthetic'):
        raise ValueError('explicit synthetic FinalCDiagnosticInputs required')
    for label in ('origin_id', 'record_id', 'labor_unit_id', 'income_unit_id', 'scale_unit_id'):
        if type(getattr(inputs, label)) is not str or not getattr(inputs, label).strip():
            raise ValueError('explicit origin, record and unit identifiers required')
    return _named_declarations(inputs.declarations)


def _named_declarations(declarations):
    if type(declarations) is not tuple:
        raise ValueError('immutable declaration tuple required')
    result = {}
    for item in declarations:
        if type(item) is not tuple or len(item) != 2:
            raise ValueError('named declaration pairs required')
        name, declaration = item
        if type(name) is not str or not name or name in result:
            raise ValueError('unique declaration names required')
        if (type(declaration) is not DeclaredValue or not _immutable(declaration.value)
                or not _immutable(declaration.state)):
            raise ValueError('immutable DeclaredValue required')
        if any(type(value) is not str for value in (
                declaration.origin_id, declaration.record_id, declaration.source)):
            raise ValueError('declaration identifier strings required')
        result[name] = declaration
    return result


def evaluate_declared_final_c_diagnostics(inputs: FinalCDiagnosticInputs) -> FinalCDiagnosticReport:
    """Evaluate each supported quantity from its declared synthetic dependencies.

    Required numeric names and contract names are listed by the derive calls.
    C, g and Z are flat tuples with explicit cell alignment. Each declaration
    carries the same origin and record IDs plus a nonempty source description.
    A PROVEN contract declaration has the literal value True.
    """
    declarations = _declarations(inputs)
    quantities = {}

    def derive(name, dependencies, expression, unit):
        values, reasons, sources = {}, [], []
        for dependency in dependencies:
            if dependency in quantities:
                quantity = quantities[dependency]
                if quantity.status != 'COMPUTED':
                    reasons.extend(f'{dependency}/{reason}' for reason in quantity.reasons)
                else:
                    values[dependency] = quantity.value
                    sources.extend(quantity.sources)
                continue
            declaration = declarations.get(dependency)
            if declaration is None:
                reasons.append(f'{dependency}/missing declaration')
            elif (type(declaration.state) is not str or declaration.state != 'PROVEN'
                  or declaration.value is None):
                reasons.append(f'{dependency}/state or value unresolved')
            elif declaration.origin_id != inputs.origin_id or declaration.record_id != inputs.record_id:
                reasons.append(f'{dependency}/origin or record mismatch')
            elif type(declaration.source) is not str or not declaration.source.strip():
                reasons.append(f'{dependency}/source unresolved')
            elif dependency in _CONTRACTS and declaration.value is not True:
                reasons.append(f'{dependency}/contract unresolved')
            else:
                values[dependency] = declaration.value
                sources.append(declaration.source)
        source_labels = tuple(dict.fromkeys(sources))
        if reasons:
            quantities[name] = DiagnosticQuantity(None, 'UNPROVEN', unit, tuple(reasons), source_labels)
            return
        try:
            value = _number(expression(values))
        except (ValueError, TypeError, OverflowError, ZeroDivisionError) as error:
            quantities[name] = DiagnosticQuantity(None, 'DOMAIN_INVALID', unit, (str(error),), source_labels)
            return
        quantities[name] = DiagnosticQuantity(value, 'COMPUTED', unit, (), source_labels)

    derive('Q_raw', ('q_raw',), lambda v: _number(v['q_raw']), 'raw_labor')
    derive('Q_C', (
        'C', 'g', 'Z', 'cell_weight', 'W_in', 'gamma_H', 'phi_H', 'alphac_H',
        'alphal_H', 'final_c', 'cell_alignment', 'measure_contract', 'foc_contract',
    ), _labor_from_consumption, 'per_H_labor')
    derive('M', ('C', 'g', 'cell_weight', 'gamma_K', 'nu_K', 'cell_alignment',
                 'measure_contract'), _moment, 'consumption_moment')
    derive('B', ('v', 'L_A1', 'a1_column_contract'), _payroll, 'provincial_income')
    derive('t_H', ('M', 'p', 'alpha_l', 'W', 'nu_K', 'outer_contract'),
           _index, 'per_H_labor_index')
    derive('T_prov', ('H', 't_H'),
           lambda v: _nonnegative(v['H']) * v['t_H'], 'provincial_labor_index')
    derive('D_Q', ('Q_C', 'Q_raw', 'q_raw_contract', 'labor_comparison_contract'),
           lambda v: v['Q_C'] - v['Q_raw'], 'per_H_labor')
    derive('I_hh_raw', ('H', 'W_in', 'Q_raw', 'q_raw_contract', 'income_contract'),
           lambda v: _income(v, 'Q_raw'), 'provincial_income')
    derive('I_hh_C', ('H', 'W_in', 'Q_C', 'income_contract'),
           lambda v: _income(v, 'Q_C'), 'provincial_income')
    derive('R_raw', ('I_hh_raw', 'B', 'income_contract'),
           lambda v: v['I_hh_raw'] - v['B'], 'provincial_income')
    derive('R_C', ('I_hh_C', 'B', 'income_contract'),
           lambda v: v['I_hh_C'] - v['B'], 'provincial_income')
    derive('Delta_index_labor', ('Q_raw', 't_H', 'q_raw_contract', 'labor_comparison_contract'),
           lambda v: v['Q_raw'] - v['t_H'], 'per_H_labor')
    derive('R_index', ('B', 'H', 'W', 't_H', 'outer_contract'),
           lambda v: v['B'] - _nonnegative(v['H']) * _nonnegative(v['W']) * v['t_H'],
           'provincial_income')
    return FinalCDiagnosticReport(
        inputs, inputs.origin_id, inputs.record_id,
        (inputs.labor_unit_id, inputs.income_unit_id, inputs.scale_unit_id),
        tuple(quantities.items()),
    )


def _same_declared_identity(expected, supplied):
    if type(expected) is not type(supplied):
        return False
    if expected is None:
        return False
    if type(expected) is tuple:
        return bool(expected) and len(expected) == len(supplied) and all(
            _same_declared_identity(left, right) for left, right in zip(expected, supplied))
    if type(expected) is str:
        return bool(expected.strip()) and expected == supplied
    if type(expected) is float:
        return isfinite(expected) and isfinite(supplied) and expected.hex() == supplied.hex()
    return expected == supplied


def _check_declared_link(name, link, inputs):
    if link is None:
        return DeclaredLinkCheck(name, 'UNPROVEN', ('missing link',))
    reasons = []
    for side, declaration in (('expected', link.expected), ('supplied', link.supplied)):
        if (type(declaration.state) is not str or declaration.state != 'PROVEN'
                or declaration.value is None):
            reasons.append(f'{side}/state or value unresolved')
        if declaration.origin_id != inputs.origin_id or declaration.record_id != inputs.record_id:
            reasons.append(f'{side}/origin or record mismatch')
        if not declaration.source.strip():
            reasons.append(f'{side}/source unresolved')
    if not reasons and not _same_declared_identity(link.expected.value, link.supplied.value):
        reasons.append('declared identities differ or contain unresolved values')
    status = 'UNPROVEN' if reasons else 'MATCHED_DECLARATIONS'
    return DeclaredLinkCheck(name, status, tuple(reasons))


def evaluate_declared_bound_final_c_diagnostics(inputs, *, links):
    """Compare synthetic companion declarations before the existing arithmetic.

    Matching preserves each original field's evidence state. Missing or failed
    links block only their declared dependencies. The returned report retains
    both original inputs and links, alongside the effective diagnostic inputs.
    Actual source authenticity and linkage to numeric payloads require an
    independently supplied provenance adapter.
    """
    declarations = _declarations(inputs)
    if type(links) is not tuple:
        raise ValueError('immutable record link tuple required')
    known_names = {name for name, _ in _LINK_DEPENDENCIES}
    links_by_name = {}
    link_declarations = []
    for link in links:
        if (type(link) is not DeclaredRecordLink or type(link.name) is not str
                or link.name not in known_names or link.name in links_by_name):
            raise ValueError('unique known DeclaredRecordLink required')
        links_by_name[link.name] = link
        link_declarations.extend(((f'{link.name}/expected', link.expected),
                                  (f'{link.name}/supplied', link.supplied)))
    _named_declarations(tuple(link_declarations))
    checks = []
    blocked_fields = set()
    for name, dependencies in _LINK_DEPENDENCIES:
        check = _check_declared_link(name, links_by_name.get(name), inputs)
        checks.append(check)
        if check.status != 'MATCHED_DECLARATIONS':
            blocked_fields.update(dependencies)
    effective = replace(inputs, declarations=tuple(
        (name, replace(declaration, state='UNPROVEN') if name in blocked_fields else declaration)
        for name, declaration in declarations.items()))
    return FinalCBindingReport(inputs, links, tuple(checks),
                               evaluate_declared_final_c_diagnostics(effective))
