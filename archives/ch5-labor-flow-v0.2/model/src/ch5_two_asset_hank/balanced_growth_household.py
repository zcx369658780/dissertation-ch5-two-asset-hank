"""Household inputs in units of the common real trend."""

from dataclasses import replace
from math import isfinite

from .multi_province.temp31_ha_taxfree_bootstrap import require_netwage_inputs


def normalize_household_for_growth(params, inputs, growth, *, illiquid_valuation_rate=0.):
    """Transform constant returns and CRRA utility at a continuous trend rate.

    The level wage, transfer, and asset adjustment floor scale with the trend.
    Hours are stationary when the level disutility coefficient scales with
    trend**(1 - gamma_c). The reference date has trend level one. The original
    interest rates still apply to cash receipts. Subtracting growth from them
    here accounts for changes in the unit of wealth. A separate illiquid
    holding gain changes the wealth drift, and its counterpart belongs in
    the valuation account. At stationary normalized balances, level net
    financial transactions are trend growth times net wealth less the
    holding gain on illiquid wealth.

    Use the state-constrained solver with constant illiquid returns. The
    borrowing spread stays in level rate points. For log utility an additive
    deterministic term can be removed from the value function.
    """
    require_netwage_inputs(inputs)
    if not isfinite(growth):
        raise ValueError("the continuous trend rate must be finite")
    if not isfinite(illiquid_valuation_rate):
        raise ValueError("the illiquid valuation rate must be finite")
    discount = params.rho - (1. - params.gamma_c) * growth
    if discount <= 0. or not isfinite(discount):
        raise ValueError("the normalized household discount must be positive and finite")
    return replace(params, rho=discount), replace(
        inputs, r_a=inputs.r_a + illiquid_valuation_rate - growth, r_b=inputs.r_b - growth,
    )
