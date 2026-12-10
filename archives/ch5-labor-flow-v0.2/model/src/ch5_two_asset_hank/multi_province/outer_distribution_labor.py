"""Pointwise original Frisch kernel on saved raw C, integrated with unchanged g.

This is an external supplied-data path, not an HA call or runtime permission.
It never uses aggregate Ct in the allocation formula, renormalizes a column or
density, adds a z factor, or changes the existing A1 employment scaling.
"""
from math import isfinite

from .outer_a1_scale import (
    A1ScaleLedger, PrecomputedSourceLabor, SOURCE_DISTRIBUTION_H_LABOR, prepare_a1_scales,
)
from .outer_consumption_snapshot import _validate, require_consumption_snapshot_binding
from .outer_one_turn import SuppliedLaborStage, _household_view, _json, _matrix, _vector
from .outer_payroll_tax import _number, _require


def prepare_distribution_labor_stage(
    household_batch, scales, entering_firm_wages, destination_taxes,
    phi_destination_origin, sigma_destination_origin, *, gamma_c, phi_l, np,
):
    """Apply the unchanged destination-tax kernel per C cell, then original-g sum.

    Returns H-scaled source labor; the existing A1 adapter multiplies p once.
    Every origin must have its own same-request snapshot. Aggregate-only or
    partial replies are refused rather than filled from Ct or another origin.
    """
    _require(type(scales) is A1ScaleLedger, 'EXACT_A1_SCALE_LEDGER_REQUIRED')
    rebuilt = prepare_a1_scales(scales.context, scales.entering_snapshot,
                               scales.employment_inputs, h_unit_id=scales.h_unit_id)
    _require(rebuilt == scales, 'A1_SCALE_CONTENT_MISMATCH')
    values = _household_view(household_batch, scales)
    context, n = scales.context, len(scales.context.province_order)
    snapshots = getattr(household_batch, 'consumption_snapshots', None)
    requests = getattr(household_batch.prepared, 'requests', None)
    _require(type(snapshots) is tuple and len(snapshots) == n
             and type(requests) is tuple and len(requests) == n
             and all(s is not None for s in snapshots),
             'COMPLETE_RAW_CONSUMPTION_SNAPSHOTS_REQUIRED')
    wages, taxes = _vector(entering_firm_wages, n), _vector(destination_taxes, n)
    phi, sigma = _matrix(phi_destination_origin, n), _matrix(sigma_destination_origin, n)
    rows = _json(scales.entering_snapshot)
    _require(all('wjt' in row and 'tau' in row for row in rows),
             'ENTERING_LABOR_PRICE_FIELDS_REQUIRED')
    _require(wages == tuple(_number(row['wjt']) for row in rows)
             and taxes == tuple(_number(row['tau']) for row in rows),
             'ENTERING_LABOR_PRICES_MISMATCH')
    gamma, elasticity = _number(gamma_c), _number(phi_l)
    _require(gamma > 0 and elasticity > 0, 'ORIGINAL_POSITIVE_LABOR_POWERS_REQUIRED')
    _require(all(v > 0 for row in phi for v in row), 'POSITIVE_PHI_REQUIRED')
    columns = []
    for origin, (request, snapshot) in enumerate(zip(requests, snapshots)):
        _require(request.context is context and request.origin_index == origin,
                 'CONSUMPTION_ORIGIN_OR_CONTEXT_MISMATCH')
        require_consumption_snapshot_binding(snapshot, request, context.grid_sha256)
        _validate(snapshot, np)
        c, g = snapshot.consumption, snapshot.density
        _require(bool((c > 0).all()) and bool((g >= 0).all()),
                 'POSITIVE_C_NONNEGATIVE_ORIGINAL_G_REQUIRED')
        column = []
        for destination in range(n):
            base = (wages[destination] * (1 - taxes[destination] - sigma[destination][origin])
                    / phi[destination][origin])
            _require(isfinite(base) and base >= 0, 'ORIGINAL_NONNEGATIVE_WAGE_BASE_REQUIRED')
            try:
                with np.errstate(over='raise', invalid='raise', divide='raise'):
                    kernel = c ** (-gamma / elasticity) * base ** (1 / elasticity)
                    q = float(np.sum(kernel * g * snapshot.cell_weight))
                    labor = q * scales.household_h_by_origin[origin]
            except (FloatingPointError, OverflowError, ZeroDivisionError) as exc:
                raise ValueError('DISTRIBUTION_FRISCH_DOMAIN_FAILURE') from exc
            _require(isfinite(labor) and labor >= 0, 'FINITE_NONNEGATIVE_LABOR_REQUIRED')
            column.append(labor)
        columns.append(tuple(column))
    matrix = tuple(tuple(columns[i][j] for i in range(n)) for j in range(n))
    source = PrecomputedSourceLabor(
        context, scales.household_h_by_origin, matrix,
        semantics=SOURCE_DISTRIBUTION_H_LABOR,
        consumption_snapshot_sha256_by_origin=tuple(s.snapshot_sha256 for s in snapshots))
    # Ct remains only the existing outer stage's identity/summary handoff. It is
    # deliberately absent from the kernel above and is not replaced or repriced.
    return SuppliedLaborStage(source, values['ct'], wages, taxes, phi, sigma)
