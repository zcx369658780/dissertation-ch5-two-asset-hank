"""Conditional placement of local public and enterprise assets across banks."""

from dataclasses import dataclass

import numpy as np
from scipy.optimize import linprog


@dataclass(frozen=True)
class IntermediaryFunding:
    public_bonds_by_issuer: np.ndarray
    enterprise_loans_by_borrower: np.ndarray
    interprovincial_funding: np.ndarray


def allocate_intermediary_funding(net_household_deposits, public_issuer_caps, public_bond_total):
    """Clear aggregate principal while minimizing transfers between branches.

    Rows in the transfer matrix supply funds and columns receive them.
    Only the public bonds have issuer caps. Enterprise loan capacity is an
    open assumption. Regional banks can borrow and lend across provinces.
    """
    deposits = np.asarray(net_household_deposits, dtype=float)
    caps = np.asarray(public_issuer_caps, dtype=float)
    if deposits.ndim != 1 or not deposits.size or caps.shape != deposits.shape:
        raise ValueError("deposits and issuer caps must be nonempty conformable vectors")
    if not np.isfinite(deposits).all() or not np.isfinite(caps).all() or np.any(caps < 0.):
        raise ValueError("deposits must be finite and issuer caps finite and nonnegative")
    if not np.isfinite(public_bond_total) or public_bond_total < 0.:
        raise ValueError("the public bond total must be finite and nonnegative")
    if public_bond_total > min(caps.sum(), deposits.sum()):
        raise ValueError("aggregate funding or public issuance is insufficient")

    n = deposits.size
    enforce_branch = np.c_[np.eye(n), np.eye(n), -np.eye(n)]
    total_constraints = np.zeros((2, 3 * n))
    total_constraints[0, :n] = 1.
    total_constraints[1, n:2 * n] = 1.
    loan_total = deposits.sum() - public_bond_total
    fit = linprog(
        np.r_[np.zeros(2 * n), np.ones(n)], A_eq=total_constraints,
        b_eq=(public_bond_total, loan_total), A_ub=enforce_branch, b_ub=deposits,
        bounds=[(0., cap) for cap in caps] + [(0., None)] * (2 * n), method="highs",
    )
    if not fit.success:
        raise ValueError(f"intermediary funding failed: {fit.message}")
    bonds, loans, _ = np.split(fit.x, 3)
    net = deposits - bonds - loans
    supplies, needs = np.maximum(net, 0.), np.maximum(-net, 0.)
    amount = needs.sum()
    transfers = np.outer(supplies, needs) / amount if amount else np.zeros((n, n))
    return IntermediaryFunding(bonds, loans, transfers)
