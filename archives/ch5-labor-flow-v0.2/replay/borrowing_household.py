"""Household solver for credit pricing with explicit gross loan and deposit flows."""
import numpy as np

from solve_v4 import (
    HouseholdSolver, V010_RESOURCE_CONVENTION, induced_coordinate_drift, make_kfe_input,
    solve_state_constrained_hjb, solve_stationary_kfe, temp31_asset_return_initial_arrays,
)


class CreditHouseholdSolver(HouseholdSolver):
    def __init__(self, grid, parameters, numerics, spread):
        super().__init__(grid, parameters, numerics)
        if not np.isfinite(spread) or spread < 0:
            raise ValueError("Borrowing spread must be nonnegative and finite")
        self.spread = spread

    def solve(self, inputs, seed):
        ra, rb = inputs.r_a, inputs.r_b
        if seed is None:
            seed, _ = temp31_asset_return_initial_arrays(
                dict(rah=ra, rb=rb, rb_gap=self.spread, Tt=0), self.grid, self.parameters, inputs,
                resource_convention=V010_RESOURCE_CONVENTION,
            )
        solution = solve_state_constrained_hjb(
            self.grid, self.parameters, inputs, seed, 0, self.spread, self.numerics,
            allow_zero_asset_entry=True, taper_illiquid_return=False, damp_liquid_updates=True,
        )
        if not solution.converged:
            raise RuntimeError(f"HJB reached {solution.iterations} iterations with residual {solution.residual:g}")
        generator, policy = solution.generator, solution.policy
        transition = generator[self.perm][:, self.perm]
        cell_weights = np.gradient(self.grid.a)[:, None, None] * np.gradient(self.grid.b)[None, :, None]
        distribution = solve_stationary_kfe(
            make_kfe_input(transition, self.box.shape, np.broadcast_to(cell_weights, self.box.shape)),
            self.box,
        )
        mass = distribution.mass.transpose(1, 0, 2)
        for coordinate, field in ((self.a, "mu_a"), (self.b, "mu_b")):
            actual = induced_coordinate_drift(generator, coordinate.ravel(order="F"))
            np.testing.assert_allclose(actual, policy[field].ravel(order="F"), atol=2e-11, rtol=2e-12)
        c, ell, d, cost = (policy[key] for key in ("consumption", "labor", "transfer", "adjustment_cost"))
        wage_income = inputs.wages[0] * self.z * ell
        liquid_interest = (rb + self.spread*(self.b < 0))*self.b
        np.testing.assert_allclose(ra*self.a + d, policy["mu_a"], atol=1e-11, rtol=1e-12)
        np.testing.assert_allclose(
            liquid_interest + wage_income - c - d - cost, policy["mu_b"], atol=1e-11, rtol=1e-12,
        )
        def mean(array):
            return float(np.sum(array*mass))
        gamma, nu = self.parameters.gamma_c, self.parameters.phi
        loan = mean(np.maximum(-self.b, 0))
        moments = dict(
            a=mean(self.a), b=mean(self.b), deposits=mean(np.maximum(self.b, 0)), borrowing=loan,
            consumption=mean(c), adjustment_cost=mean(cost), wage_cash=mean(wage_income),
            labor_moment=mean(self.z**(1+1/nu)*c**(-gamma/nu)),
            drift_a=mean(policy["mu_a"]), drift_b=mean(policy["mu_b"]),
            hjb_residual=solution.residual, kfe_residual=distribution.diagnostics.stationarity_sup,
            mass_sum=float(mass.sum()), closed_classes=distribution.diagnostics.closed_class_count,
            a_upper_mass=float(mass[:, -1, :].sum()), a_zero_mass=float(mass[:, 0, :].sum()),
            b_upper_mass=float(mass[-1].sum()), b_lower_mass=float(mass[0].sum()),
            household_liquid_interest=mean(liquid_interest), intermediary_interest_margin=self.spread*loan,
            iterations=solution.iterations,
        )
        np.testing.assert_allclose(
            moments["household_liquid_interest"] + moments["intermediary_interest_margin"],
            rb*moments["b"], atol=1e-11, rtol=1e-12,
        )
        return moments, dict(value=solution.value, mass=mass, **policy)

