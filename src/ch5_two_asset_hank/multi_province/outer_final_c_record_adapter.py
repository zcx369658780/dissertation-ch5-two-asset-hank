"""Bind declared synthetic parameter/price companions to diagnostic values.

Producer IDs and evidence states are caller declarations. This module checks
their consistency and retains next-iteration wages separately from current
inputs. It neither loads external objects nor authenticates their producers.
"""

from dataclasses import dataclass, replace

from .outer_final_c_diagnostics import (
    DeclaredLinkCheck,
    DeclaredRecordLink,
    DeclaredValue,
    FinalCBindingReport,
    _declarations,
    _named_declarations,
    _number,
    evaluate_declared_bound_final_c_diagnostics,
)


_CURRENT_FIELDS = {
    'kernel_parameters': ('gamma_K', 'nu_K'),
    'household_inputs': ('W_in', 'alphal_H'),
    'outer_prices': ('W', 'alpha_l', 'v', 'L_A1'),
}
_RECORD_FIELDS = {**_CURRENT_FIELDS, 'next_wage': ('W_next',)}


@dataclass(frozen=True)
class SyntheticCompanionRecord:
    role: str
    entering_iteration: int
    producer_record_id: str
    declarations: tuple[tuple[str, DeclaredValue], ...]


@dataclass(frozen=True)
class SyntheticFinalCRecordReport:
    entering_iteration: int
    records: tuple[SyntheticCompanionRecord, ...]
    record_checks: tuple[DeclaredLinkCheck, ...]
    binding: FinalCBindingReport


def _field_summary(declarations, names, inputs):
    values, sources, reasons = [], [], []
    for name in names:
        declaration = declarations.get(name)
        if declaration is None:
            values.append(None)
            reasons.append(f'{name}/missing declaration')
            continue
        values.append(declaration.value)
        sources.append(declaration.source)
        if declaration.state != 'PROVEN' or declaration.value is None:
            reasons.append(f'{name}/state or value unresolved')
        if declaration.origin_id != inputs.origin_id or declaration.record_id != inputs.record_id:
            reasons.append(f'{name}/origin or record mismatch')
        if not declaration.source.strip():
            reasons.append(f'{name}/source unresolved')
    return DeclaredValue(
        tuple(values), 'UNPROVEN' if reasons else 'PROVEN',
        inputs.origin_id, inputs.record_id, ' | '.join(dict.fromkeys(sources)),
    ), tuple(reasons)


def _record_summary(record, names, inputs, iteration):
    declaration, reasons = _field_summary(dict(record.declarations), names, inputs)
    if record.entering_iteration != iteration:
        reasons += ('entering iteration mismatch',)
    if not record.producer_record_id.strip():
        reasons += ('producer record unresolved',)
    if reasons:
        declaration = replace(declaration, state='UNPROVEN')
    return declaration, reasons


def evaluate_synthetic_final_c_records(inputs, *, entering_iteration, records, links):
    """Compare three current companion groups and retain an optional next wage.

    Current groups compare their actual declared numeric fields with those in
    ``inputs`` using the existing recursive identity rules. ``links`` supplies
    the remaining seven provenance groups. Missing records affect only the
    corresponding arithmetic dependencies. Next-wage checks have no current
    arithmetic dependencies. All inputs must belong to an explicit synthetic
    case, and all declaration states retain their original evidence meaning.
    """
    declarations = _declarations(inputs)
    if type(entering_iteration) is not int or entering_iteration < 0:
        raise ValueError('nonnegative integer entering iteration required')
    if type(records) is not tuple or type(links) is not tuple:
        raise ValueError('immutable record and link tuples required')
    records_by_role = {}
    for record in records:
        if (type(record) is not SyntheticCompanionRecord or type(record.role) is not str
                or record.role not in _RECORD_FIELDS or record.role in records_by_role):
            raise ValueError('unique known SyntheticCompanionRecord required')
        if (type(record.entering_iteration) is not int or record.entering_iteration < 0
                or type(record.producer_record_id) is not str):
            raise ValueError('explicit companion iteration and producer identifier required')
        fields = _named_declarations(record.declarations)
        if set(fields) - set(_RECORD_FIELDS[record.role]):
            raise ValueError('known fields for the companion role required')
        records_by_role[record.role] = record
    for link in links:
        if (type(link) is not DeclaredRecordLink or type(link.name) is not str
                or link.name in _CURRENT_FIELDS):
            raise ValueError('only remaining provenance links may be supplied')

    generated_links, record_reasons = [], {}
    for role, names in _CURRENT_FIELDS.items():
        record = records_by_role.get(role)
        if record is None:
            record_reasons[role] = ('missing companion record',)
            continue
        expected, expected_reasons = _field_summary(declarations, names, inputs)
        supplied, supplied_reasons = _record_summary(record, names, inputs, entering_iteration)
        generated_links.append(DeclaredRecordLink(role, expected, supplied))
        record_reasons[role] = tuple(f'expected/{reason}' for reason in expected_reasons) + supplied_reasons

    binding = evaluate_declared_bound_final_c_diagnostics(inputs, links=(*links, *generated_links))
    checks_by_name = {check.name: check for check in binding.checks}
    record_checks = [DeclaredLinkCheck(
        role, checks_by_name[role].status,
        tuple(dict.fromkeys((*record_reasons[role], *checks_by_name[role].reasons))),
    ) for role in _CURRENT_FIELDS]

    next_record = records_by_role.get('next_wage')
    next_reasons = ('missing companion record',)
    if next_record is not None:
        _, next_reasons = _record_summary(next_record, ('W_next',), inputs, entering_iteration + 1)
        next_value = dict(next_record.declarations).get('W_next')
        if next_value is not None:
            try:
                if _number(next_value.value) < 0:
                    raise ValueError('nonnegative next wage required')
            except (ValueError, TypeError, OverflowError):
                next_reasons += ('W_next/domain invalid',)
    record_checks.append(DeclaredLinkCheck(
        'next_wage', 'UNPROVEN' if next_reasons else 'DECLARED_FOR_NEXT_ITERATION', next_reasons,
    ))
    return SyntheticFinalCRecordReport(entering_iteration, records, tuple(record_checks), binding)
