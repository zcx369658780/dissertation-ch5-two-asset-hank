"""Opt-in V010 numerical initial guess; not a stationary cash-flow policy.

No production entry imports this module. Calling the array initializer or its
root solver requires a separately authorized scientific execution budget.
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Mapping

import numpy as np
from scipy.optimize import brentq

from ..contracts import EconomicParams
from ..temp31_netwage_economics import matlab_faithful_illiquid_return
from .temp31_ha_taxfree_bootstrap import Temp31NetWageInputs, require_netwage_inputs

if TYPE_CHECKING:
    from ..temp31_netwage_hjb import Temp31NetWageHJBGrid


V010_RESOURCE_CONVENTION = "V010_TOTAL_WEALTH_NUMERICAL_INITIAL_GUESS"


def initial_nonlabor_resources(
    a: float,
    b: float,
    effective_return: float,
    liquid_return: float,
    transfer_income: float,
) -> float:
    """Build the numerical-guess resource, preserving the sign of each income."""
    values = (a, b, effective_return, liquid_return, transfer_income)
    if not all(math.isfinite(x) for x in values):
        raise ValueError("initial resource inputs must be finite")
    capital_income = a * effective_return
    liquid_income = b * liquid_return
    resources = capital_income + liquid_income + transfer_income
    if not math.isfinite(resources):
        raise ValueError("initial resources overflowed")
    return float(resources)


def _v010_labor_guess(
    wage: float, resources: float, gamma_c: float, phi: float
) -> float:
    """Frozen positive-consumption Brent bracket; no retry or domain repair."""
    if not all(math.isfinite(x) for x in (wage, resources, gamma_c, phi)):
        raise ValueError("labor-guess inputs must be finite")
    if min(wage, gamma_c, phi) <= 0.0:
        raise ValueError("labor guess requires positive wage and preference powers")
    lower = max(0.0, -resources / wage) + 1e-12
    if not lower < 1024.0:
        raise ValueError("frozen labor bracket is empty")

    def residual(labor: float) -> float:
        consumption = wage * labor + resources
        if not math.isfinite(consumption) or consumption <= 0.0:
            raise ValueError("labor residual left the positive-consumption domain")
        return labor - wage ** (1.0 / phi) * consumption ** (-gamma_c / phi)

    return float(brentq(
        residual, lower, 1024.0, xtol=1e-12, rtol=1e-12, maxiter=100
    ))


def temp31_asset_return_initial_arrays(
    state: Mapping[str, object],
    grid: Temp31NetWageHJBGrid,
    params: EconomicParams,
    inputs: Temp31NetWageInputs,
    *,
    resource_convention: str,
) -> tuple[np.ndarray, np.ndarray]:
    """Use one resource definition in the labor root, c0 and initial utility.

    The required convention labels a total-wealth numerical seed. It does not
    assert costless liquidation or zero drift in both economic accounts.
    A future caller must seal the inputs and F-order V0 identity before HJB.
    """
    if resource_convention != V010_RESOURCE_CONVENTION:
        raise ValueError("the numerical initial-guess convention must be explicit")
    require_netwage_inputs(inputs)
    if inputs.labor_weights.shape != (1,) or float(inputs.labor_weights[0]) != 1.0:
        raise ValueError("this frozen initial guess requires one unit-weight labor category")
    if params.gamma_c == 1.0:
        raise ValueError("the frozen CRRA initial-value expression requires gamma_c != 1")
    if not math.isfinite(params.rho) or params.rho <= 0.0:
        raise ValueError("initial value requires a positive discount rate")
    rah, rb, rb_gap, transfer_income = (
        float(state[name]) for name in ("rah", "rb", "rb_gap", "Tt")
    )
    if not all(math.isfinite(x) for x in (rah, rb, rb_gap, transfer_income)):
        raise ValueError("entering financial state must be finite")
    if rah != inputs.r_a or rb != inputs.r_b:
        raise ValueError("entering state and net-wage consumer rates disagree")
    shape = (grid.b.size, grid.a.size, grid.z.size)
    value = np.empty(shape, dtype="<f8", order="F")
    labor = np.empty(shape, dtype="<f8", order="F")
    for k, z in enumerate(grid.z):
        wage = float(inputs.wages[0] * z)
        for j, a in enumerate(grid.a):
            effective_return = float(matlab_faithful_illiquid_return(a, grid.a[-1], rah))
            for i, b in enumerate(grid.b):
                liquid_return = rb + (rb_gap if b < 0.0 else 0.0)
                resources = initial_nonlabor_resources(
                    float(a), float(b), effective_return, liquid_return, transfer_income
                )
                solved_labor = _v010_labor_guess(wage, resources, params.gamma_c, params.phi)
                consumption = wage * solved_labor + resources
                if not math.isfinite(consumption) or consumption <= 0.0:
                    raise ValueError("initial consumption must be positive and finite")
                initial_utility = (
                    consumption ** (1.0 - params.gamma_c) / (1.0 - params.gamma_c)
                    - solved_labor ** (1.0 + params.phi) / (1.0 + params.phi)
                )
                value[i, j, k] = initial_utility / params.rho
                labor[i, j, k] = solved_labor
    if not np.isfinite(value).all() or not np.isfinite(labor).all():
        raise ValueError("initial arrays must be finite")
    if np.any(np.diff(value, axis=0) <= 0.0) or np.any(np.diff(value, axis=1) <= 0.0):
        raise ValueError("V0 must have positive liquid and illiquid asset slopes")
    value.flags.writeable = False
    labor.flags.writeable = False
    return value, labor
