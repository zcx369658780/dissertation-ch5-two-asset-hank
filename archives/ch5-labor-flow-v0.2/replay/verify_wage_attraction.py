"""Independently recompute labor access and accounts from saved household policies."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from ch5_two_asset_hank.contracts import EconomicParams
from ch5_two_asset_hank.corrected_diagnostic.contracts import CorrectedDiagnosticGrid
from ch5_two_asset_hank.corrected_diagnostic.generator import assemble_consumed_drift_generator
from ch5_two_asset_hank.kfe import _closed_classes
from ch5_two_asset_hank.multi_province.worksite_labor import paper_disutility
from ch5_two_asset_hank.state_constrained_ha import solve_grid_joint_branch


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ci(path):
    return json.loads(path.read_text(encoding="utf-8"))


def max_hamiltonian(value, b, a, z, wage, ra, rb, spread, params):
    da = np.diff(value, axis=1) / np.diff(a)[None, :, None]
    db = np.diff(value, axis=0) / np.diff(b)[:, None, None]
    best = np.full(value.shape, -np.inf)
    liquid_income = (rb + spread*(b < 0))*b
    directions = ((-1, slice(1, None)), (1, slice(None, -1)))
    for a_sign, ai in directions:
        for b_sign, bi in directions:
            va, vb = da[bi, :, :], db[:, ai, :]
            option = solve_grid_joint_branch(
                liquid_income[bi, None, None], ra*a[None, ai, None], wage*z[None, None, :],
                a[None, ai, None], va, vb, a_sign, b_sign, params, True,
            )
            best[bi, ai, :] = np.maximum(
                best[bi, ai, :], option.utility + va*option.mu_a + vb*option.mu_b,
            )
    if not np.isfinite(best).all():
        raise ValueError("The saved policy has a state without a finite Hamiltonian")
    return best


def verify(directory, *, write_receipts=True):
    anchor_path = Path(__file__).parent / "inputs/POPULATION_GDP_2022.json"
    inp, result, data = ci(directory / "INPUT.json"), ci(directory / "RESULT.json"), ci(anchor_path)
    assert inp["anchors_sha256"] == digest(anchor_path)
    if inp["runner_sha256"] not in {digest(path) for path in anchor_path.parent.parent.glob("solve*.py")}:
        raise ValueError("The exact run source is unavailable")
    src_dir = Path(__import__("ch5_two_asset_hank").__file__).resolve().parents[2]
    for file, expected in inp["model_sha256"].items():
        if digest(src_dir / file) != expected:
            raise ValueError(f"Model source differs from the run: {file}")
    solver_path = anchor_path.parent.parent / "borrowing_household.py"
    if digest(solver_path) != inp["household_solver_sha256"]:
        raise ValueError("The spread-aware household solver differs from the run")
    names = inp["names"]
    all_names = [a["province"] for a in data["anchors"]]
    indices = [all_names.index(name) for name in names]
    y = np.array([data["anchors"][i]["gdp_cny"] / 100_000 for i in indices])
    pop = np.array([data["anchors"][i]["population"] / 100 for i in indices])
    pars, settings = inp["parameters"], inp["settings"]
    ra, rb = result["r_a"], result["r_b"]
    spread = float(settings["borrowing_spread"])
    assert spread == result["borrowing_spread"]
    nu, ga = pars["phi"], pars["gamma_c"]
    chi0, chi1, bar = (pars[k] for k in ("chi_0", "chi_1", "a_bar"))
    economic_params = EconomicParams(**pars)
    qz = np.asarray(inp["productivity_generator"])
    baseline_qz = np.array([[-1.,1.],[1.,-1.]])/3
    np.testing.assert_allclose(data["productivity_generator"],baseline_qz,atol=1e-15,rtol=0)
    np.testing.assert_allclose(qz,baseline_qz*(3/settings["duration_years"]),atol=1e-15,rtol=0)
    keys = ("mass", "hjb", "hjb_optimality", "kfe", "budget_a", "budget_b", "drift_a", "drift_b",
            "upper_a_mass", "upper_b_mass", "outer_a_principal_share", "outer_b_principal_share")
    maxima = dict.fromkeys(keys, 0.0)
    aggregate, pins = [], {}
    for i, name in enumerate(names):
        policy_path = directory / f"POLICY_{i:02}.npz"
        pins[policy_path.name] = digest(policy_path)
        with np.load(policy_path, allow_pickle=False) as items:
            a, b, z, mass, value, c, l, d, recorded_cost, mu_a, mu_b = (
                items[key] for key in ("a", "b", "z", "mass", "value", "consumption", "labor", "transfer",
                                        "adjustment_cost", "mu_a", "mu_b")
            )
        for array in (a, b, z, mass, value, c, l, d, recorded_cost, mu_a, mu_b):
            if not np.isfinite(array).all():
                raise ValueError(f"Nonfinite policy array for {name}")
        for axis, actual in zip(("a", "b", "z"), (a, b, z), strict=True):
            np.testing.assert_array_equal(actual, inp["axes"][axis])
        grid = CorrectedDiagnosticGrid(b, a, z)
        generator = assemble_consumed_drift_generator(
            grid, mu_b=mu_b, mu_a=mu_a, z_generator=qz,
        ).q
        _, closed = _closed_classes(generator, 1e-11)
        assert len(closed) == 1 and mass.min() >= -1e-12 and c.min() > 0 and l.min() > 0
        np.testing.assert_allclose(mass.sum(axis=(0,1)),inp["stationary_productivity_weights"],atol=1e-11,rtol=0)
        ac, bc, zz = a[None, :, None], b[:, None, None], z[None, None, :]
        wage = result["province"][name]["equivalent_wage"]
        labor_cash = wage * zz * l
        cost = chi0 * np.abs(d) + 0.5 * chi1 * d**2 / np.maximum(ac, bar)
        np.testing.assert_allclose(recorded_cost, cost, rtol=1e-12, atol=1e-12)
        utility = (np.log(c) if ga == 1 else c**(1-ga)/(1-ga)) - l**(1+nu)/(1+nu)
        f = lambda v: v.ravel(order="F")
        mean = lambda v: float(np.sum(mass*v))
        hamiltonian = max_hamiltonian(value, b, a, z, wage, ra, rb, spread, economic_params)
        liquid_interest = (rb + spread*(bc < 0))*bc
        values = (
            abs(mass.sum() - 1), np.max(np.abs(pars["rho"] * f(value) - f(utility) - generator @ f(value))),
            np.max(np.abs(pars["rho"] * value - hamiltonian - value @ qz.T)),
            np.max(np.abs(generator.T @ f(mass))),
            np.max(np.abs(ra * ac + d - mu_a)),
            np.max(np.abs(liquid_interest + labor_cash - d - cost - c - mu_b)),
            abs(mean(mu_a)), abs(mean(mu_b)),
            mass[:, -1, :].sum(), mass[-1].sum(),
            float(np.sum(ac * mass * (ac >= a[-1]/2)) / max(mean(ac), 1e-15)),
            float(np.sum(bc * mass * (bc >= b[-1]/2)) / max(mean(np.maximum(bc, 0)), 1e-15)),
        )
        maxima = {k: float(max(maxima[k], v)) for k, v in zip(keys, values, strict=True)}
        aggregate.append([mean(v) * pop[i] for v in (
            ac, bc, c, cost, labor_cash, zz**(1+1/nu) * c**(-ga/nu),
            np.maximum(bc, 0), np.maximum(-bc, 0), liquid_interest,
        )])

    A, B, C, cost, resident_wages, labor_moment, deposits, debtors, net_interest = np.asarray(aggregate).T
    path = directory / "BILATERAL.npz"
    pins[path.name] = digest(path)
    with np.load(path, allow_pickle=False) as stored:
        w = stored["worksite_wage"]
        cash = stored["payroll"]
        labor = stored["labor"]
        holdings = stored["equity_ownership"]
        tax_rate = np.zeros(len(names))
        worksite = settings.get("payroll_test_worksite")
        if worksite is not None:
            tax_rate[names.index(worksite)] = settings["payroll_test_rate"]
        if "payroll_withholding_by_worksite" in inp:
            np.testing.assert_array_equal(tax_rate, inp["payroll_withholding_by_worksite"])
            recorded_gross = stored["gross_payroll"]
            recorded_withheld = stored["payroll_withholding"]
            booked_receipts = np.array([result["province"][n]["payroll_withholding_received_model"] for n in names])
        else:
            recorded_gross = cash
            recorded_withheld = np.zeros_like(cash)
            booked_receipts = np.zeros(len(names))
    gross = w[:, None] * labor
    withholding = tax_rate[:, None] * gross
    withheld_by_site = withholding.sum(axis=1)
    wedge = np.asarray(data["behavior_wedge"])[np.ix_(indices, indices)]
    fit_path = anchor_path.parent.parent/"runs/50-census-bilateral-labor-flow-calibration/FITTED_FLOW_COEFFICIENTS.json"
    preview_path = anchor_path.parent.parent/"runs/53-worksite-wage-attraction/SENSITIVITY.json"
    if (digest(fit_path)!=inp["fit_sha256"] or digest(preview_path)!=inp["preview_sha256"]
            or digest(anchor_path.parent.parent/"solve_labor_access.py")!=inp["helper_sha256"]):
        raise ValueError("Route inputs or shared household driver differ from the saved run")
    fit = ci(fit_path)
    assert fit["origin_and_destination_order"] == names and nu == 5 and inp["extra_wage_elasticity"] == 0.05
    assert inp["assumed_frozen_share"] == 0.2
    access = np.asarray(next(k for k in fit["sensitivities"] if k["assumed_national_outside"]==0.2)["coefficient_destination_origin"])
    np.testing.assert_array_equal(access,inp["route_access_matrix"])
    base_psi = paper_disutility(y/pop,0.5)
    reconstruct_labor = (labor_moment * access * ((1-tax_rate[:,None]-wedge)*w[:,None]/base_psi)**(1/nu)
                         * (w[:,None]/w[None,:])**inp["extra_wage_elasticity"])
    np.testing.assert_allclose(reconstruct_labor,labor,rtol=2e-12,atol=0)
    equivalent=(np.sum(reconstruct_labor*w[:,None]*(1-tax_rate[:,None]),axis=0)/labor_moment)**(nu/(1+nu))
    used_wages=np.array([result["province"][name]["equivalent_wage"] for name in names])
    equivalent_error=float(np.max(abs(np.log(equivalent/used_wages))))
    assert equivalent_error <= 5e-8
    access_receipt=dict(extra_wage_elasticity=0.05, equivalent_wage_log_error=equivalent_error,
                        bilateral_max_relative_error=float(np.max(abs(reconstruct_labor/labor-1))))
    K, Z = (np.array([result["province"][name][key] for name in names])
            for key in ("productive_capital_model", "productivity"))
    production = Z * K**settings["alpha"] * labor.sum(axis=1)**(1-settings["alpha"])
    tax = settings["capital_tax"] * settings["alpha"] * production
    investment = settings["delta"] * K
    government_debt = B.sum() * y / y.sum()
    bank_margin = spread * debtors
    remitted = np.array([result["province"][n]["bank_remittance_model"] for n in names])
    g = np.array([result["province"][n]["government_purchases_model"] for n in names])
    net_goods = production - C - cost - investment - g
    export, need = np.maximum(net_goods, 0), np.maximum(-net_goods, 0)
    sum_trade = max(export.sum(), need.sum())
    shipments = np.outer(need, export)/sum_trade if sum_trade > 0 else np.zeros((len(names), len(names)))
    net_shipped = shipments.sum(axis=0) - shipments.sum(axis=1)
    b = dict(
        production=max(abs(production-y)/y),
        labor_foc=max(abs((1-settings["alpha"])*production - w*labor.sum(axis=1))/y),
        capital_foc=max(abs(settings["alpha"]*production - tax - investment - ra*K)/y),
        capital_by_location=max(abs(holdings.sum(axis=1)-K)/y),
        holdings_by_resident=max(abs(holdings.sum(axis=0)-A)/y),
        worksite_labor=max(abs(reconstruct_labor-labor).max(axis=1)/labor.sum(axis=1)),
        gross_payroll=max(abs(gross-recorded_gross).sum(axis=1)/y),
        bilateral_payroll=max(abs(gross-cash-withholding).sum(axis=1)/y),
        payroll_withholding=max(abs(withholding-recorded_withheld).sum(axis=1)/y),
        payroll_receipt_counterpart=max(abs(withheld_by_site-booked_receipts)/y),
        household_payroll=max(abs(resident_wages-cash.sum(axis=0))/y),
        goods_national=abs(net_goods.sum())/y.sum(),
        goods_local_with_shipments=max(abs(net_goods-net_shipped)/y),
        current_account_with_shipments=max(abs(
            net_shipped + resident_wages - gross.sum(axis=1) + withheld_by_site
            + ra*(A-K) + rb*(B-government_debt))/y),
        intermediary=abs(deposits.sum() - debtors.sum() - government_debt.sum())/y.sum(),
        household_annual_income=max(abs(resident_wages+ra*A+net_interest-C-cost)/y),
        bank_intermediation_cash=abs(((rb+spread)*debtors).sum() + rb*government_debt.sum()
                                    - rb*deposits.sum() - remitted.sum())/y.sum(),
        bank_margin_remittances=max(abs(bank_margin-remitted)/y),
        government_cash=max(abs(tax + withheld_by_site + remitted - rb*government_debt - g)/y),
    )
    if not (g.min() >= 0 and government_debt.min() >= 0 and np.all(holdings >= 0)):
        raise ValueError("Capital, government spending, or debt is outside the modeled domain")
    assert max(b.values()) <= 1e-5
    assert max(maxima[key] for key in keys[:8]) <= 1e-7
    home_first = [n for i,n in enumerate(names) if np.argmax(reconstruct_labor[:,i])==i]
    home_share = float(np.trace(reconstruct_labor)/reconstruct_labor.sum())
    if "home_effective_labor_share" in result:
        if len(home_first) != result["home_labor_destination_count"]:
            raise ValueError("Home destination ranking differs from the saved result")
        np.testing.assert_allclose(home_share,result["home_effective_labor_share"],atol=1e-12)
    report = dict(status="FINITE_GRID_EQUILIBRIUM_REPLAYED", provinces=len(names),
                  home_first_provinces=home_first,
                  home_effective_labor_share=home_share,
                  max_relative_market_residuals={key: float(value) for key, value in b.items()},
                  household_maxima=maxima, gross_trade_model=float(shipments.sum()),
                  gross_payroll_model=float(gross.sum()), resident_payroll_model=float(cash.sum()),
                  payroll_withholding_received_model=float(withheld_by_site.sum()),
                  result_sha256=digest(directory/"RESULT.json"), input_sha256=digest(directory/"INPUT.json"),
                  policy_sha256=pins, verifier_sha256=digest(Path(__file__)), scientific_acceptance=False,
                  Results=False, REAL_GE=False) | access_receipt
    if write_receipts:
        np.savez_compressed(directory/"DOMESTIC_TRADE.npz", shipments_destination_origin=shipments, net_exports=net_shipped)
        with (directory/"VERIFICATION.json").open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
    print(json.dumps(report | {"policy_sha256": f"{len(pins)} verified fingerprints"}, ensure_ascii=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--read-only", action="store_true")
    args = cli.parse_args()
    if not args.read_only and (args.directory/"VERIFICATION.json").exists():
        cli.error("this run already has a verification receipt")
    verify(args.directory, write_receipts=not args.read_only)
