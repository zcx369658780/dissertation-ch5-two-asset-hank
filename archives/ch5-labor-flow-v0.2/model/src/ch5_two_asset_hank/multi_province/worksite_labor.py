"""Conditional worksite labor clearing for the rebuilt steady-state route."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class WorksiteLaborResult:
    worksite_wage: np.ndarray
    bilateral_labor: np.ndarray
    gross_payroll: np.ndarray
    payroll_tax: np.ndarray
    household_cash: np.ndarray
    matched_cash_payment: np.ndarray
    unverified_wedge: np.ndarray
    household_budget_wage: np.ndarray
    labor_per_moment: np.ndarray
    cash_rate: np.ndarray
    route_disutility: np.ndarray
    employer_labor_cost: np.ndarray


def paper_disutility(gdp_per_resident, maximum_difference):
    """Paper convention with worksite rows, resident columns, and fixed GDP."""
    y = np.asarray(gdp_per_resident, dtype=float)
    if y.ndim != 1 or not y.size or not np.all(np.isfinite(y) & (y > 0)):
        raise ValueError("GDP per resident must be a positive finite vector")
    if not 0 <= maximum_difference < 1:
        raise ValueError("maximum_difference must be in [0, 1)")
    worksite, resident = y[:, None], y[None, :]
    return 1 - maximum_difference * (worksite - resident) / (worksite + resident)


def _array(name, values, shape):
    array = np.asarray(values, dtype=float)
    if array.shape != shape or not np.isfinite(array).all():
        raise ValueError(f"{name} must be finite and have shape {shape}")
    return array


def solve_worksite_labor(
    *, firm_labor_bill, resident_labor_moment, destination_tax, disutility,
    behavioral_wedge, frisch_inverse, household_wage_multiplier,
    matched_migration_rate=None, worksite_labor_scale=None, worksite_cash_share=None,
    bilateral_cash_share=None,
):
    """Solve w*L=mc*(1-alpha)*Y for each worksite at frozen origin moments.

    Rows are worksites and columns are residents. The labor bill is the firm's
    first-order condition at the input output and marginal cost. Each resident
    moment already includes its population, employment and consumption weights.
    The given wage multiplier maps the cash-equivalent wage to the household
    budget under the adopted productivity and employment convention.
    The worksite wage is employer cost per effective labor unit. A
    cash share converts it to a gross cash wage, either common by worksite
    or specified by worksite and residence. Tax and migration rates are
    fractions of that gross cash wage.
    """
    bill = np.asarray(firm_labor_bill, dtype=float)
    if bill.ndim != 1 or not bill.size or not np.all(np.isfinite(bill) & (bill > 0)):
        raise ValueError("firm_labor_bill must be a positive finite vector")
    nu = float(frisch_inverse)
    if not np.isfinite(nu) or nu <= 0:
        raise ValueError("frisch_inverse must be finite and positive")

    n = bill.size
    moment = _array("resident_labor_moment", resident_labor_moment, (n,))
    tax = _array("destination_tax", destination_tax, (n,))[:, None]
    phi = _array("disutility", disutility, (n, n))
    sigma = _array("behavioral_wedge", behavioral_wedge, (n, n))
    multiplier = _array("household_wage_multiplier", household_wage_multiplier, (n,))
    paid = (np.zeros_like(sigma) if matched_migration_rate is None
            else _array("matched migration rate", matched_migration_rate, (n, n)))
    scale = (np.ones(n) if worksite_labor_scale is None
             else _array("worksite_labor_scale", worksite_labor_scale, (n,)))[:, None]
    if bilateral_cash_share is None:
        cash_fraction = (np.ones(n) if worksite_cash_share is None
                         else _array("worksite cash share", worksite_cash_share, (n,)))[:, None]
    else:
        if worksite_cash_share is not None:
            raise ValueError("specify either worksite cash share or bilateral cash share")
        cash_fraction = _array("bilateral cash share", bilateral_cash_share, (n, n))

    if np.any(moment < 0) or not np.any(moment > 0):
        raise ValueError("resident labor moments must be nonnegative with a positive total")
    if np.any(tax < 0) or np.any(sigma < 0) or np.any(phi <= 0) or np.any(multiplier <= 0) or np.any(scale <= 0):
        raise ValueError("invalid tax, behavioral wedge, disutility or scale")
    if np.any(paid < 0) or np.any(paid > sigma):
        raise ValueError("matched migration rate must be in [0, behavioral_wedge]")
    if np.any((cash_fraction <= 0) | (cash_fraction > 1)):
        raise ValueError("worksite cash share and bilateral cash share must be in (0, 1]")
    net_for_choice = 1 - tax - sigma
    if np.any(net_for_choice <= 0):
        raise ValueError("labor supply requires positive effective worksite incentives")

    supply_power = 1 / nu
    wage_power = nu / (nu + 1)
    with np.errstate(over="raise", divide="raise", invalid="raise"):
        labor_per_unit_wage = scale * (cash_fraction * net_for_choice / phi)**supply_power
        coefficient = labor_per_unit_wage @ moment
        wage = (bill / coefficient)**wage_power
        labor_per_moment = labor_per_unit_wage * wage[:, None]**supply_power
        labor = labor_per_moment * moment
        employer_cost = wage[:, None] * labor
        gross = employer_cost * cash_fraction
        cash_share = 1 - tax - paid
        cash_rate = wage[:, None] * cash_fraction * cash_share
        composite = (cash_rate * labor_per_moment).sum(axis=0)**wage_power
        route_disutility = phi * cash_share / net_for_choice / scale**nu

    return WorksiteLaborResult(
        worksite_wage=wage, bilateral_labor=labor, gross_payroll=gross, payroll_tax=tax * gross,
        household_cash=cash_share * gross, matched_cash_payment=paid * gross,
        unverified_wedge=(sigma-paid) * gross, household_budget_wage=multiplier * composite,
        labor_per_moment=labor_per_moment, cash_rate=cash_rate, route_disutility=route_disutility,
        employer_labor_cost=employer_cost,
    )
