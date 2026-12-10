"""Double entry for firm deposits and lending between bank branches."""

from dataclasses import replace
from math import isfinite

import numpy as np


def settle_intermediary_funding(
    accounts, *, enterprise_deposit_principal, enterprise_deposit_interest,
    interprovincial_funding, interbank_rate,
):
    """Record funding absent from the household-only bank liability account.

    A positive entry from branch i to j is an asset for i and a liability for
    j. Firm deposit interest is a firm receipt and a bank outlay. The returned
    principal residual can still be nonzero if funding is incomplete.
    """
    size = accounts.bank_unmatched_principal.size
    deposits = np.asarray(enterprise_deposit_principal, dtype=float)
    interest = np.asarray(enterprise_deposit_interest, dtype=float)
    funding = np.asarray(interprovincial_funding, dtype=float)
    if deposits.shape != (size,) or interest.shape != (size,) or funding.shape != (size, size):
        raise ValueError("intermediary funding must use the account's province order")
    if any(not x.all() for x in (np.isfinite(deposits), np.isfinite(interest), np.isfinite(funding))):
        raise ValueError("intermediary funding and interest must be finite")
    if np.any(deposits < 0.) or np.any(interest < 0.) or np.any(funding < 0.):
        raise ValueError("use nonnegative gross principal and interest")
    if np.any(np.diag(funding) != 0.) or np.any((deposits == 0.) & (interest != 0.)):
        raise ValueError("funding requires different branches or underlying enterprise deposits")
    if not isfinite(interbank_rate):
        raise ValueError("the interbank rate must be finite")
    net_funding_sent = funding.sum(axis=1) - funding.sum(axis=0)
    return replace(
        accounts,
        bank_unmatched_principal=accounts.bank_unmatched_principal + deposits - net_funding_sent,
        firm_budget_gap=accounts.firm_budget_gap + interest,
        intermediary_retention=accounts.intermediary_retention - interest + interbank_rate * net_funding_sent,
    )
