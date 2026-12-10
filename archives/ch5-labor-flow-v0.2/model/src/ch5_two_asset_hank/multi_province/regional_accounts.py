"""Double-entry accounts at a candidate regional stationary allocation."""

from dataclasses import dataclass, replace
from typing import Sequence

import numpy as np


Vector = Sequence[float]
Matrix = Sequence[Sequence[float]]


@dataclass(frozen=True)
class FirmAccounts:
    output: Vector
    price_adjustment_cost: Vector
    replacement_investment: Vector
    gross_payroll: Matrix
    labor_tax: Vector
    untaxed_profit: Vector
    profit_tax: Vector
    capital: Matrix
    public_capital: Vector
    net_capital_return: Vector


@dataclass(frozen=True)
class HouseholdAccounts:
    cash_wage: Vector
    capital_cash: Vector
    untapered_capital_cash: Vector
    consumption: Vector
    illiquid_principal: Vector
    adjustment_cost: Vector
    transfer: Vector
    deposits: Vector
    loans: Vector
    deposit_interest: Vector
    loan_interest: Vector


@dataclass(frozen=True)
class RegionalFiscalFinancial:
    public_bond_principal: Vector
    bond_rate: Vector
    purchases: Vector


@dataclass(frozen=True)
class CapitalCashPayments:
    """Cash settled with each recipient by production location.

    The household columns identify residence. Government receives locally.
    Enterprise loan principal and interest are booked with the same local
    intermediary. Other owners' purchases enter at their location of use.
    """

    household_by_worksite_resident: Matrix
    government_by_worksite: Vector
    other_owner_by_worksite: Vector
    other_owner_final_purchases: Vector
    enterprise_loan_principal: Vector
    enterprise_loan_interest: Vector


@dataclass(frozen=True)
class LaborCashPayments:
    """Employer cost and matched migration deductions, by worksite and residence."""

    employer_cost: Matrix
    matched_migration_payment: Matrix


@dataclass(frozen=True)
class GovernmentOwnProduction:
    """Public producer's value added included in output and government final use."""

    value_added: Vector
    employer_cost: Vector
    net_production_tax: Vector


@dataclass(frozen=True)
class ProductiveCapitalTransition:
    """Opening and closing productive-capital stocks at common prices."""

    total_opening: Vector
    total_closing: Vector
    public_opening: Vector
    public_closing: Vector


@dataclass(frozen=True)
class FixedInvestmentOutlays:
    """Annual gross fixed investment by payer at its place of use."""

    enterprise: Vector
    government: Vector
    household: Vector | None = None


@dataclass(frozen=True)
class AccountReconciliation:
    worksite_gross_payroll: np.ndarray
    resident_assigned_payroll: np.ndarray
    wage_tax_received: np.ndarray
    wage_cash_gap: np.ndarray
    private_capital_principal_gap: np.ndarray
    private_capital_income_gap: np.ndarray
    capital_price_gap: np.ndarray
    unassigned_return_gap: np.ndarray
    firm_budget_gap: np.ndarray
    household_saving: np.ndarray
    public_bond_interest: np.ndarray
    government_retention: np.ndarray
    bank_unmatched_principal: np.ndarray
    intermediary_retention: np.ndarray
    regional_goods_excess_before_trade: np.ndarray
    national_goods_excess: float
    walras_reconciliation_error: float


@dataclass(frozen=True)
class SplitLaborAccountReconciliation(AccountReconciliation):
    worksite_total_labor_cost: np.ndarray
    unallocated_employer_labor_cost: np.ndarray
    matched_migration_payment_by_worksite: np.ndarray


@dataclass(frozen=True, kw_only=True)
class HouseholdInvestmentReconciliation(AccountReconciliation):
    household_fixed_investment: np.ndarray
    household_net_lending_before_other_capital_flows: np.ndarray


@dataclass(frozen=True)
class SplitLaborHouseholdInvestmentReconciliation(SplitLaborAccountReconciliation, HouseholdInvestmentReconciliation):
    pass


def _numeric(block, size, matrix_fields=()):
    values = {}
    for key, raw in vars(block).items():
        array = np.asarray(raw, dtype=float)
        shape = (size, size) if key in matrix_fields else (size,)
        if array.shape != shape or not np.isfinite(array).all():
            raise ValueError(f"{key} must be a finite array of shape {shape}")
        values[key] = array
    return type(block)(**values)


def fixed_investment_from_transition(transition, *, total_replacement, public_replacement):
    """Combine replacement with same-price net accumulation for each payer."""
    size = len(transition.total_opening)
    k = _numeric(transition, size)
    replacement = np.asarray(total_replacement, dtype=float)
    public_replacement = np.asarray(public_replacement, dtype=float)
    if any(x.shape != (size,) or not np.isfinite(x).all() for x in (replacement, public_replacement)):
        raise ValueError("replacement must be a finite vector for each worksite")
    if (np.any(k.public_opening < 0.) or np.any(k.public_closing < 0.)
            or np.any(k.public_opening > k.total_opening) or np.any(k.public_closing > k.total_closing)):
        raise ValueError("public capital stocks must lie between zero and total productive capital")
    if np.any(public_replacement < 0.) or np.any(public_replacement > replacement):
        raise ValueError("public replacement must lie between zero and total replacement")

    public_growth = k.public_closing - k.public_opening
    private_growth = (k.total_closing - k.total_opening) - public_growth
    enterprise = replacement - public_replacement + private_growth
    government = public_replacement + public_growth
    if np.any(enterprise < 0.) or np.any(government < 0.):
        raise ValueError("capital transition implies negative gross fixed investment")
    return FixedInvestmentOutlays(enterprise, government)


def reconcile_regional_accounts(
    firm, household, fiscal_financial, *, capital_payments=None, production_taxes=None, labor_payments=None,
    fixed_investment=None, household_own_use=None, government_own_production=None,
):
    """Return prices' actual accounting residuals, including unmatched claims.

    Firm rows are worksites and columns are residents. Gross payroll less
    one modeled labor tax and matched deductions is due to residents.
    Costs outside gross cash and deductions await assignment to recipient
    accounts and final uses.
    Government purchases and public bond issuance have to be supplied.
    Government and intermediary retention remain explicit flows.
    Explicit capital settlement separates the household equity positions
    from the cash they pay and includes intermediary claims on firms.
    Net production taxes transfer income from producers to government.
    Market-price output stays in the goods account.
    Fixed investment supplies gross outlays by payer. The historical
    replacement vector is used when gross outlays are omitted. Household
    fixed outlays reduce net lending, while household saving remains the
    current cash balance before capital transactions.
    Household own-use production is already in output and consumed locally.
    It supplies final use in kind and earns no cash for the modeled producer.
    The cash household budget and cash investment outlays exclude this use.
    Government own production reassigns part of its final expenditure from
    market purchases to public production. Its labor bill moves out of
    enterprises, and its taxes on own production cancel in the public account.
    """
    size = len(firm.output)
    if size == 0:
        raise ValueError("regional accounts cannot be empty")
    f = _numeric(firm, size, ("gross_payroll", "capital"))
    h = _numeric(household, size)
    g = _numeric(fiscal_financial, size)
    household_own_use = (
        np.zeros(size) if household_own_use is None else np.asarray(household_own_use, dtype=float)
    )
    if (household_own_use.shape != (size,) or not np.isfinite(household_own_use).all()
            or np.any(household_own_use < 0)):
        raise ValueError("household own use must be finite and nonnegative at each production site")
    if np.any((household_own_use > 0) & (household_own_use > f.output)):
        raise ValueError("household own use exceeds local output")
    production_taxes = np.zeros(size) if production_taxes is None else np.asarray(production_taxes,dtype=float)
    if production_taxes.shape != (size,) or not np.isfinite(production_taxes).all():
        raise ValueError("production taxes must be a finite vector matching production sites")
    if np.any(f.capital < 0) or np.any(f.public_capital < 0) or np.any(h.illiquid_principal < 0):
        raise ValueError("capital principal must be nonnegative")
    if np.any(h.deposits < 0) or np.any(h.loans < 0) or np.any(g.public_bond_principal < 0):
        raise ValueError("deposit, loan, and public bond principal must be nonnegative")
    if np.any(f.gross_payroll < 0) or np.any((f.labor_tax < 0) | (f.labor_tax > 1)):
        raise ValueError("invalid payroll or labor tax base")
    if np.any((f.profit_tax < 0) | (f.profit_tax > 1)):
        raise ValueError("profit tax rates must lie in [0,1]")

    enterprise_investment = f.replacement_investment
    public_investment = np.zeros(size)
    household_investment = np.zeros(size)
    total_investment = f.replacement_investment
    post_household_investment = fixed_investment is not None and fixed_investment.household is not None
    if fixed_investment is not None:
        investment = _numeric(fixed_investment if post_household_investment else
                              replace(fixed_investment, household=household_investment), size)
        enterprise_investment, public_investment = investment.enterprise, investment.government
        household_investment = investment.household
        if np.any(enterprise_investment < 0.) or np.any(public_investment < 0.):
            raise ValueError("gross fixed investment must be nonnegative")
        if np.any(household_investment < 0.):
            raise ValueError("household gross fixed investment must be nonnegative")
        total_investment = enterprise_investment + public_investment + household_investment

    wage_bill = f.gross_payroll.sum(axis=1)
    tax_wage = wage_bill * f.labor_tax
    net_of_tax = f.gross_payroll * (1-f.labor_tax[:, None])
    employer_bill = wage_bill
    if labor_payments is not None:
        labor_payments = _numeric(labor_payments, size, ("employer_cost", "matched_migration_payment"))
        if np.any(labor_payments.employer_cost < f.gross_payroll):
            raise ValueError("cash payroll exceeds employer cost")
        matched = labor_payments.matched_migration_payment
        if np.any(matched < 0) or np.any(matched > net_of_tax):
            raise ValueError("matched migration payments exceed net cash or are negative")
        net_of_tax = net_of_tax - matched
        employer_bill = labor_payments.employer_cost.sum(axis=1)
    public_production_reclassification = np.zeros(size)
    if government_own_production is not None:
        public = _numeric(government_own_production, size)
        if (np.any(public.value_added < 0.)
                or np.any(public.value_added > f.output - household_own_use)
                or np.any(public.value_added > g.purchases)):
            raise ValueError("government own production must fit local output and government final use")
        if np.any(public.employer_cost < 0.) or np.any(public.employer_cost > employer_bill):
            raise ValueError("government employer cost must fit the total local labor bill")
        public_production_reclassification = public.value_added - public.employer_cost - public.net_production_tax

    assigned_resident_cash = net_of_tax.sum(axis=0)
    missing_wage = assigned_resident_cash - h.cash_wage

    principal_gap = f.capital.sum(axis=0) - h.illiquid_principal
    if capital_payments is None:
        capital_due = f.capital.T @ f.net_capital_return
        private_income_at_worksite = f.capital.sum(axis=1) * f.net_capital_return
        public_income = f.public_capital * f.net_capital_return
        capital_payments = CapitalCashPayments(
            f.capital * f.net_capital_return[:, None], public_income,
            np.zeros(size), np.zeros(size), np.zeros(size), np.zeros(size),
        )
    else:
        capital_payments = _numeric(capital_payments, size, ("household_by_worksite_resident",))
        if (np.any(capital_payments.enterprise_loan_principal < 0)
                or np.any(capital_payments.enterprise_loan_interest < 0)
                or np.any(capital_payments.other_owner_final_purchases < 0)):
            raise ValueError("enterprise credit and other owner final purchases must be nonnegative")
        capital_due = capital_payments.household_by_worksite_resident.sum(axis=0)
        private_income_at_worksite = capital_payments.household_by_worksite_resident.sum(axis=1)
        public_income = capital_payments.government_by_worksite
    cap_gap = capital_due - h.capital_cash
    price_gap = capital_due - h.untapered_capital_cash
    return_gap = h.untapered_capital_cash - h.capital_cash

    profit_tax = f.profit_tax * np.maximum(f.untaxed_profit, 0.)
    producer_cash_output = f.output - household_own_use
    firm_gap = (producer_cash_output - employer_bill - profit_tax - private_income_at_worksite
                - public_income - enterprise_investment - f.price_adjustment_cost
                - capital_payments.other_owner_by_worksite - capital_payments.enterprise_loan_interest - production_taxes
                - public_production_reclassification)
    household_saving = (h.cash_wage + h.capital_cash + h.deposit_interest - h.loan_interest
                        + h.transfer - h.consumption - h.adjustment_cost)

    household_net_lending = household_saving - household_investment

    bond_interest = g.public_bond_principal * g.bond_rate
    unmatched_bank_principal = h.deposits - h.loans - g.public_bond_principal - capital_payments.enterprise_loan_principal
    bank_retention = h.loan_interest + bond_interest + capital_payments.enterprise_loan_interest - h.deposit_interest
    government_retention = tax_wage + profit_tax + public_income - h.transfer - bond_interest - g.purchases + production_taxes
    government_retention = government_retention - public_investment + public_production_reclassification

    regional_goods = (f.output - household_own_use - h.consumption - h.adjustment_cost - total_investment
                      - f.price_adjustment_cost - g.purchases - capital_payments.other_owner_final_purchases)
    goods = float(regional_goods.sum())
    other_owner_retention = capital_payments.other_owner_by_worksite - capital_payments.other_owner_final_purchases
    counterpart_sum = float(
        (firm_gap + household_net_lending + government_retention + bank_retention
         + other_owner_retention + missing_wage + cap_gap).sum()
    )
    extras = {}
    result_type = AccountReconciliation
    if labor_payments is not None:
        unallocated_cost = (labor_payments.employer_cost - f.gross_payroll).sum(axis=1)
        matched_by_worksite = matched.sum(axis=1)
        counterpart_sum += float(unallocated_cost.sum() + matched_by_worksite.sum())
        result_type = SplitLaborAccountReconciliation
        extras = {
            "worksite_total_labor_cost": employer_bill,
            "unallocated_employer_labor_cost": unallocated_cost,
            "matched_migration_payment_by_worksite": matched_by_worksite,
        }
    if post_household_investment:
        result_type = (HouseholdInvestmentReconciliation if labor_payments is None
                       else SplitLaborHouseholdInvestmentReconciliation)
        extras.update(
            household_fixed_investment=household_investment,
            household_net_lending_before_other_capital_flows=household_net_lending,
        )
    return result_type(
        wage_bill, assigned_resident_cash, tax_wage, missing_wage, principal_gap, cap_gap,
        price_gap, return_gap, firm_gap, household_saving, bond_interest,
        government_retention, unmatched_bank_principal, bank_retention, regional_goods,
        goods, goods-counterpart_sum, **extras,
    )
