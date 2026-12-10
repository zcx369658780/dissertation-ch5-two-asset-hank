"""Net-wage household solver using one state-constrained policy and generator."""

from dataclasses import dataclass
from math import isfinite

import numpy as np
from scipy import sparse
from scipy.optimize import brentq
from scipy.sparse.linalg import spsolve

from .corrected_diagnostic.contracts import CorrectedDiagnosticGrid
from .corrected_diagnostic.generator import assemble_consumed_drift_generator
from .multi_province.temp31_ha_taxfree_bootstrap import require_netwage_inputs
from .temp31_netwage_economics import matlab_faithful_illiquid_return


@dataclass(frozen=True)
class JointControls:
    consumption: float | np.ndarray
    labor: float | np.ndarray
    transfer: float | np.ndarray
    adjustment_cost: float | np.ndarray
    mu_a: float | np.ndarray
    mu_b: float | np.ndarray
    utility: float | np.ndarray


def solve_joint_branch(
    *, liquid_resources, illiquid_income, wage, a, value_a, value_b,
    direction_a, direction_b, params, allow_zero_asset_entry=False,
):
    """Maximize the local Hamiltonian in one pair of signed drift regions.

    A liquid shadow value prices the joint cash budget. For a fixed shadow
    value, consumption, labor and transfer each solve a concave problem.
    Enforcing the liquid drift sign can bind that budget at zero drift.
    """
    if min(wage, value_b) <= 0 or not all(map(isfinite, (wage, value_a, value_b))):
        raise ValueError("joint policy requires a positive wage and liquid slope")
    if direction_a not in (-1, 1) or direction_b not in (-1, 1):
        raise ValueError("drift directions must be -1 or 1")
    scale = max(a, params.a_bar)
    curvature = params.chi_1 / scale
    chi = params.chi_0
    gamma = params.gamma_c
    nu = params.phi
    zero_illiquid_transfer = -illiquid_income

    def controls(shadow):
        c = shadow**(-1/gamma)
        labor = (wage * shadow)**(1/nu)
        if a == 0 and not allow_zero_asset_entry:
            d = 0.
        else:
            ratio = value_a/shadow - 1.
            d = (min(ratio+chi, 0.) + max(ratio-chi, 0.)) / curvature
            d = (max(d, zero_illiquid_transfer) if direction_a > 0
                 else min(d, zero_illiquid_transfer))
        cost = chi*abs(d) + .5*curvature*d*d
        resources = liquid_resources + wage*labor - d - cost
        return c, labor, d, cost, resources

    c, labor, d, cost, resources = controls(value_b)
    mu_b = resources - c
    if direction_b * mu_b < 0.:
        def drift(shadow):
            trial_c, _, _, _, trial_resources = controls(shadow)
            return trial_resources - trial_c

        lower = upper = value_b
        for _ in range(96):
            if mu_b < 0.:
                upper *= 2
                if drift(upper) >= 0.:
                    break
            else:
                lower *= .5
                if drift(lower) <= 0.:
                    break
        else:
            raise ValueError("failed to bracket a feasible liquid shadow price")
        root = brentq(drift, lower, upper, xtol=np.finfo(float).tiny, rtol=4*np.finfo(float).eps)
        c, labor, d, cost, resources = controls(root)
        if resources <= 0 or abs(resources-c) > 1e-11*max(1., c):
            raise ValueError("joint zero-liquid-drift budget failed")
        # At a binding budget, consumption equals resources to machine precision.
        c = resources
        mu_b = 0.

    utility = (np.log(c) if gamma == 1. else c**(1-gamma)/(1-gamma)) - labor**(1+nu)/(1+nu)
    return JointControls(c, labor, d, cost, illiquid_income+d, mu_b, float(utility))


def _bracketed_grid_shadow(drift, initial, needs_higher):
    """Solve the monotone cash constraint within adjacent factor-two brackets."""
    trial = initial.copy()
    previous = trial.copy()
    expansion = np.where(needs_higher,2.,.5)
    remaining = np.ones(trial.shape,dtype=bool)
    for _ in range(96):
        previous[remaining] = trial[remaining]
        trial[remaining] *= expansion[remaining]
        residual = drift(trial)
        remaining = np.where(needs_higher,residual<0.,residual>0.)
        if not np.any(remaining):
            break
    else:
        raise ValueError("failed to bracket a feasible liquid shadow price")
    low, high = np.minimum(previous,trial), np.maximum(previous,trial)
    for _ in range(54):
        middle = .5*(low+high)
        negative = drift(middle) < 0.
        low = np.where(negative,middle,low)
        high = np.where(negative,high,middle)
    return .5*(low+high)


def solve_grid_joint_branch(
    liquid_resources, illiquid_income, wage, asset, value_a, value_b,
    direction_a, direction_b, params, allow_zero_asset_entry,
):
    """Evaluate one signed Hamiltonian branch for all states that admit it."""
    shape = value_a.shape
    liquid, income, wage, asset, va, vb = np.broadcast_arrays(
        liquid_resources,illiquid_income,wage,asset,value_a,value_b,
    )
    curvature = params.chi_1 / np.maximum(asset,params.a_bar)
    locked = (asset==0.) & (not allow_zero_asset_entry)
    chi, gamma, nu = params.chi_0, params.gamma_c, params.phi
    clamp = np.maximum if direction_a > 0 else np.minimum

    def controls(shadow, cash, earned, price, marginal_a, cost_curvature, frozen):
        c = shadow**(-1/gamma)
        labor = (price*shadow)**(1/nu)
        ratio = marginal_a/shadow-1.
        d = (np.minimum(ratio+chi,0.)+np.maximum(ratio-chi,0.))/cost_curvature
        d = np.where(frozen,0.,clamp(d,-earned))
        cost = chi*np.abs(d) + .5*cost_curvature*d*d
        return c,labor,d,cost,cash+price*labor-d-cost-c

    inputs = (liquid,income,wage,va,curvature,locked)
    c,labor,d,cost,mu_b = controls(vb,*inputs)
    binding = direction_b * mu_b < 0.
    if np.any(binding):
        restricted = tuple(field[binding] for field in inputs)

        def drift(shadow):
            return controls(shadow,*restricted)[-1]

        roots = _bracketed_grid_shadow(drift,vb[binding],mu_b[binding]<0.)
        c_bound,labor[binding],d[binding],cost[binding],gap = controls(roots,*restricted)
        if np.any(c_bound+gap<=0.) or np.any(np.abs(gap)>1e-11*np.maximum(1.,c_bound)):
            raise ValueError("joint zero-liquid-drift budget failed")
        c[binding] = c_bound+gap
        mu_b[binding] = 0.
    utility = (np.log(c) if gamma == 1. else c**(1-gamma)/(1-gamma))-labor**(1+nu)/(1+nu)
    return JointControls(c.reshape(shape),labor.reshape(shape),d.reshape(shape),cost.reshape(shape),
                         (income+d).reshape(shape),mu_b.reshape(shape),utility.reshape(shape))


@dataclass(frozen=True)
class StateConstrainedHJB:
    value: np.ndarray
    policy: dict[str, np.ndarray]
    generator: sparse.csr_matrix
    iterations: int
    converged: bool
    value_change: float
    residual: float
    max_row_sum: float
    damped_updates: int


def induced_coordinate_drift(generator, coordinate):
    """Evaluate the first jump moment using differences along each edge."""
    edges = generator.tocoo()
    differences = coordinate[edges.col]-coordinate[edges.row]
    return np.bincount(edges.row,weights=edges.data*differences,minlength=generator.shape[0])


def monotone_liquid_update(current, proposed):
    """Shorten the implicit step before any positive liquid slope reaches zero."""
    slopes = np.diff(proposed,axis=0)
    rejected = slopes <= 0.
    if not np.any(rejected):
        return proposed, 1.
    previous = np.diff(current,axis=0)[rejected]
    fraction = float(.9*np.min(previous/(previous-slopes[rejected])))
    accepted = current+fraction*(proposed-current)
    if not np.all(np.diff(accepted,axis=0)>0.) or np.array_equal(accepted,current):
        raise ValueError("implicit update lacks a representable positive-slope step")
    return accepted, fraction


def _policy_at(value, grid, params, wage, liquid_resources, illiquid_income, allow_zero_asset_entry):
    db = np.diff(value, axis=0) / np.diff(grid.b)[:, None, None]
    da = np.diff(value, axis=1) / np.diff(grid.a)[None, :, None]
    if np.any(db<=0.):
        i,j,k = (int(index) for index in np.argwhere(db<=0.)[0])
        raise ValueError(f"nonpositive one-sided liquid slope {db[i,j,k]:.8g} at state {(i,j,k)}")
    names = ("consumption", "labor", "transfer", "adjustment_cost", "mu_a", "mu_b", "utility")
    arrays = {name: np.empty(grid.shape) for name in names}
    best = np.full(grid.shape,-np.inf)
    directions = ((-1,slice(1,None)),(1,slice(None,-1)))
    for direction_a, ai in directions:
        for direction_b, bi in directions:
            va,vb = da[bi,:,:],db[:,ai,:]
            p = solve_grid_joint_branch(
                liquid_resources[bi,None,None],illiquid_income[None,ai,None],wage[None,None,:],
                grid.a[None,ai,None],va,vb,direction_a,direction_b,params,allow_zero_asset_entry,
            )
            score = p.utility+va*p.mu_a+vb*p.mu_b
            improved = score > best[bi,ai,:]
            np.copyto(best[bi,ai,:],score,where=improved)
            for name in names:
                np.copyto(arrays[name][bi,ai,:],getattr(p,name),where=improved)
    if not np.all(np.isfinite(best)):
        raise FloatingPointError("joint Hamiltonian has a nonfinite grid score")
    return arrays


def solve_state_constrained_hjb(
    grid, params, inputs, initial_value, transfer_income, borrowing_rate_gap, numerics,
    *, allow_zero_asset_entry=False, taper_illiquid_return=True, damp_liquid_updates=False,
):
    """Solve with a shared conservative operator and recompute final residual."""
    require_netwage_inputs(inputs)
    if (inputs.wages.size != 1 or inputs.labor_weights[0] != 1. or numerics.delta <= 0
            or numerics.max_iterations < 1 or numerics.convergence_tolerance <= 0):
        raise ValueError("invalid state-constrained HJB inputs")
    value = np.array(initial_value, dtype=float, copy=True)
    if value.shape != (grid.b.size, grid.a.size, grid.z.size) or not np.isfinite(value).all():
        raise ValueError("initial value does not match the HJB grid")
    z_generator = grid.switch_matrix
    box = CorrectedDiagnosticGrid(grid.b, grid.a, grid.z)
    wage = inputs.wages[0] * grid.z
    liquid = (inputs.r_b + (grid.b < 0)*borrowing_rate_gap)*grid.b + transfer_income
    illiquid = grid.a * (matlab_faithful_illiquid_return(grid.a, grid.a[-1], inputs.r_a)
                        if taper_illiquid_return else inputs.r_a)
    identity = sparse.eye(box.size, format="csr")

    def evaluate(array):
        policy = _policy_at(array, box, params, wage, liquid, illiquid, allow_zero_asset_entry)
        operator = assemble_consumed_drift_generator(
            box, mu_b=policy["mu_b"], mu_a=policy["mu_a"], z_generator=z_generator,
        )
        return policy, operator

    policy, operator = evaluate(value)
    step = numerics.delta
    damped_updates = 0
    for iteration in range(1, numerics.max_iterations+1):
        v = value.ravel(order="F")
        rhs = policy["utility"].ravel(order="F") + v/step
        updated = spsolve((params.rho+1/step)*identity-operator.q, rhs)
        if not np.isfinite(updated).all():
            raise FloatingPointError("implicit household step returned nonfinite values")
        if damp_liquid_updates:
            accepted, fraction = monotone_liquid_update(value,updated.reshape(box.shape,order="F"))
            updated = accepted.ravel(order="F")
            damped_updates += fraction < 1.
        change = float(np.max(np.abs(updated-v)))
        value = updated.reshape(box.shape, order="F")
        try:
            policy, operator = evaluate(value)
        except ValueError as error:
            raise ValueError(f"implicit step {iteration}: {error}") from error
        error = params.rho*updated - policy["utility"].ravel(order="F") - operator.q@updated
        residual = float(np.max(np.abs(error)))
        converged = change <= numerics.convergence_tolerance and residual <= numerics.convergence_tolerance
        if converged:
            break

    return StateConstrainedHJB(value, policy, operator.q, iteration, converged,
                               change, residual, operator.max_abs_q_one, damped_updates)
