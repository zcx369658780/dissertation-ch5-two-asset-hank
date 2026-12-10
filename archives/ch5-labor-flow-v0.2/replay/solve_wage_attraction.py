"""National equilibrium for the frozen run-53 bilateral wage-attraction candidate."""
import argparse
import json
import subprocess
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
from scipy.optimize import brentq
from scipy.interpolate import RegularGridInterpolator


from ch5_two_asset_hank.contracts import EconomicParams
from ch5_two_asset_hank.multi_province.temp31_ha_taxfree_bootstrap import (
    netwage_inputs,
    supplied_initial_net_wage_record,
)
from ch5_two_asset_hank.multi_province.worksite_labor import paper_disutility, solve_worksite_labor
from ch5_two_asset_hank.temp31_netwage_hjb import Temp31NetWageHJBNumerics


from solve_labor_access import sha256, write_json, asset_grid, initialize_worker, solve_worker
from scipy.special import logsumexp


def clear_routes(*, firm_labor_bill, resident_labor_moment, destination_tax, disutility,
                 behavioral_wedge, frisch_inverse, household_wage_multiplier):
    eta = 1/frisch_inverse
    extra = 0.05
    log_kernel = (np.log(resident_labor_moment)[None,:]
                  + eta*np.log((1-destination_tax[:,None]-behavioral_wedge)/disutility))
    log_bill = np.log(firm_labor_bill)
    log_w = (log_bill-logsumexp(log_kernel,axis=1))/(1+eta)
    for _ in range(64):
        update = (log_bill-logsumexp(log_kernel-extra*log_w[None,:],axis=1))/(1+eta+extra)
        error = np.max(np.abs(update-log_w))
        log_w = update
        if error < 1e-14:
            break
    else:
        raise RuntimeError("Relative-worksite-wage clearing did not converge")
    effective_psi = disutility*np.exp(-extra*frisch_inverse*(log_w[:,None]-log_w[None,:]))
    flows = solve_worksite_labor(firm_labor_bill=firm_labor_bill,resident_labor_moment=resident_labor_moment,
            destination_tax=destination_tax,disutility=effective_psi,behavioral_wedge=behavioral_wedge,
            frisch_inverse=frisch_inverse,household_wage_multiplier=household_wage_multiplier)
    np.testing.assert_allclose(flows.worksite_wage,np.exp(log_w),rtol=1e-12,atol=0)
    return flows


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("run", type=Path)
    cli.add_argument("--provinces", nargs="+", default=["广东", "西藏"])
    cli.add_argument("--rates", type=float, nargs="+", default=[0.03, 0.04, 0.047])
    cli.add_argument("--root", action="store_true")
    cli.add_argument("--alpha", type=float, default=0.33)
    cli.add_argument("--delta", type=float, default=0.06)
    cli.add_argument("--capital-tax", type=float, default=0.15)
    cli.add_argument("--liquid-rate", type=float, default=0.02)
    cli.add_argument("--discount", type=float, default=0.05)
    cli.add_argument("--entry-scale", type=float, default=0.5)
    cli.add_argument("--amax", type=float, default=1500)
    cli.add_argument("--bmax", type=float, default=240)
    cli.add_argument("--mesh", type=int, default=1)
    cli.add_argument("--wage-start-factor", type=float, default=1)
    cli.add_argument("--hjb-step", type=float, default=10)
    cli.add_argument("--workers", type=int, default=2)
    cli.add_argument("--relaxation", type=float, default=1.18)
    cli.add_argument("--seed-run", required=True)
    cli.add_argument("--borrowing-spread", type=float, default=0.)
    cli.add_argument("--chi1", type=float)
    cli.add_argument("--duration-years", type=float, default=3.)
    cli.add_argument("--payroll-test-worksite")
    cli.add_argument("--payroll-test-rate", type=float, default=0.)
    cli.add_argument("--max-feedback-rounds", type=int)
    args = cli.parse_args()
    directory = Path(__file__).resolve().parent
    input_file = directory / "inputs/POPULATION_GDP_2022.json"
    data = json.loads(input_file.read_text(encoding="utf-8"))
    all_names = tuple(row["province"] for row in data["anchors"])
    names = all_names if args.provinces == ["all"] else tuple(args.provinces)
    if len(names) < 2 or len(set(names)) != len(names):
        cli.error("choose at least two distinct provinces")
    ids = [all_names.index(name) for name in names]
    n = len(ids)
    population = np.array([data["anchors"][i]["population"] / 100 for i in ids])
    output = np.array([data["anchors"][i]["gdp_cny"] / 100_000 for i in ids])
    z_total = output.sum()
    wedge = np.asarray(data["behavior_wedge"])[np.ix_(ids, ids)]
    paper_route_disutility = paper_disutility(output / population, 0.5)
    fit_path = directory / "runs/50-census-bilateral-labor-flow-calibration/FITTED_FLOW_COEFFICIENTS.json"
    preview_path = directory / "runs/53-worksite-wage-attraction/SENSITIVITY.json"
    fit = json.loads(fit_path.read_bytes())
    preview = json.loads(preview_path.read_bytes())
    for path, pin in (fit["input_sha256"] | preview["input_sha256"]).items():
        if sha256(directory / path) != pin:
            raise ValueError(f"Candidate input mismatch: {path}")
    seed = Path(args.seed_run)
    if (tuple(preview["names"]) != names or tuple(fit["origin_and_destination_order"]) != names
            or preview["phi"] != 5 or n != 31 or not 1 <= args.max_feedback_rounds <= 64
            or not args.root
            or sha256(seed/"VERIFICATION.json") != preview["input_sha256"]["runs/41-national-henan-payroll-test-mesh4/VERIFICATION.json"]):
        raise ValueError("Candidate requires its verified run-41 seed, 31 provinces and bounded root search")
    selected = next(x for x in fit["sensitivities"] if x["assumed_national_outside"]==0.2)
    route_access = np.asarray(selected["coefficient_destination_origin"])
    screen_case = next(c for c in preview["cases"]["bilateral20"] if c["extra_elasticity"]==0.05)
    if not np.all(np.isfinite(route_access) & (route_access > 0)):
        raise ValueError("Invalid bilateral multiplier")
    np.testing.assert_array_equal(np.diag(route_access),1.)
    payroll_tax_rate = np.zeros(n)
    if not np.isfinite(args.payroll_test_rate) or not 0 <= args.payroll_test_rate < 1:
        cli.error("Payroll test rate must be finite and in [0, 1)")
    if args.payroll_test_rate and args.payroll_test_worksite is None:
        cli.error("A nonzero payroll test requires a worksite")
    if args.payroll_test_worksite is not None:
        if args.payroll_test_worksite not in names:
            cli.error("The payroll test worksite must be in the simulation")
        payroll_tax_rate[names.index(args.payroll_test_worksite)] = args.payroll_test_rate
    if np.any(1 - payroll_tax_rate[:, None] - wedge <= 0):
        cli.error("Net worksite incentives must be positive")
    theta = args.alpha
    rb = args.liquid_rate
    bill = (1-theta) * output
    taxes = args.capital_tax * theta * output
    parameters = EconomicParams(**data["household_parameters"])
    parameters = replace(parameters, a_bar=args.entry_scale, rho=args.discount,
                         chi_1=parameters.chi_1 if args.chi1 is None else args.chi1)
    # An access weight multiplies the route's labor coefficient. With Frisch
    # elasticity 1/phi this is equivalent to scaling the disutility denominator
    # by access**(-phi). The household labor curvature itself stays fixed.
    disutility = paper_route_disutility / route_access**parameters.phi
    if not np.isfinite(disutility).all():
        cli.error("Cross-province labor access weight creates nonfinite disutility")
    if not np.isfinite(args.duration_years) or args.duration_years <= 0:
        cli.error("Income-state duration must be positive and finite")
    baseline_qz = np.asarray(data["productivity_generator"], dtype=float)
    np.testing.assert_allclose(baseline_qz, np.array([[-1., 1.],[1., -1.]])/3, atol=1e-15, rtol=0)
    productivity_generator = baseline_qz * (3./args.duration_years)
    grid = asset_grid(data | {"productivity_generator": productivity_generator}, args.amax, args.bmax, args.mesh)
    if args.borrowing_spread < 0 or not np.isfinite(args.borrowing_spread):
        cli.error("The borrowing spread must be finite and nonnegative")
    numerics = Temp31NetWageHJBNumerics(args.hjb_step, 3e-9, 400, 1e-12)
    worktree = Path(__import__("ch5_two_asset_hank").__file__).resolve().parents[2]
    run = args.run.resolve()
    if run.parent != (directory / "runs").resolve():
        cli.error("write runs immediately below the route runs directory")
    seed_rows = json.loads((seed/"RESULT.json").read_bytes())["province"]
    seed_moment = population*np.array([seed_rows[k]["labor_moment"] for k in names])
    initial_flows = clear_routes(firm_labor_bill=bill,resident_labor_moment=seed_moment,
            destination_tax=payroll_tax_rate,disutility=disutility,behavioral_wedge=wedge,
            frisch_inverse=parameters.phi,household_wage_multiplier=np.ones(n))
    np.testing.assert_allclose(initial_flows.bilateral_labor,screen_case["labor_worksite_residence"],rtol=1e-12,atol=0)
    np.testing.assert_allclose(initial_flows.worksite_wage,screen_case["worksite_wage"],rtol=1e-12,atol=0)
    run.mkdir()
    pool = ProcessPoolExecutor(max_workers=min(n, args.workers), initializer=initialize_worker,
                               initargs=(grid, parameters, numerics, args.borrowing_spread))
    write_json(run / "INPUT.json", dict(
        settings=vars(args) | {"run": str(run)}, names=names,
        anchors_sha256=sha256(input_file), runner_sha256=sha256(Path(__file__)),
        source_head=subprocess.check_output(["git", "-C", str(worktree), "rev-parse", "HEAD"], text=True).strip(),
        seed_verification_sha256=sha256(Path(args.seed_run) / "VERIFICATION.json") if args.seed_run else None,
        model_sha256={file.relative_to(worktree).as_posix(): sha256(file)
                      for file in sorted((worktree / "src/ch5_two_asset_hank").rglob("*.py"))},
        parameters=asdict(parameters), numerics=asdict(numerics),
        axes={axis: getattr(grid, axis).tolist() for axis in ("a", "b", "z")},
        productivity_generator=productivity_generator.tolist(), stationary_productivity_weights=[.5,.5],
        fiscal_rule="capital rental tax, payroll withholding received at worksite, and local bank margin fund debt interest and purchases",
        payroll_withholding_by_worksite=payroll_tax_rate.tolist(),
        payroll_withholding_evidence="illustrative account test; no observed deduction entered",
        geography="31-province closed economy" if n == 31 else "closed regional diagnostic with zero external flows",
        bank_margin_resident_province="Borrowing spread times gross borrower principal, paid to resident-province government",
        household_solver_sha256=sha256(directory/"borrowing_household.py"),
        closed_country=True, local_price_numeraire=1, scientific_acceptance=False, Results=False, REAL_GE=False,
        labor_access_definition="run-50 bilateral 20% matrix times contemporaneous (worksite/home wage)**0.05",
        route_access_matrix=route_access.tolist(), extra_wage_elasticity=0.05, assumed_frozen_share=0.20,
        fit_sha256=sha256(fit_path), preview_sha256=sha256(preview_path), helper_sha256=sha256(directory/"solve_labor_access.py"),
    ))

    def log(row):
        with (run / "TRACE.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        print(json.dumps(row, ensure_ascii=False, allow_nan=False), flush=True)

    value_seeds = [None] * n
    nu, gamma = parameters.phi, parameters.gamma_c
    wages = np.full(n, (bill.sum() / population.sum()) ** ((nu + gamma) / (nu + 1))) * args.wage_start_factor
    if args.seed_run:
        seed = Path(args.seed_run)
        verified = json.loads((seed / "VERIFICATION.json").read_text(encoding="utf-8"))
        input_seed = json.loads((seed / "INPUT.json").read_text(encoding="utf-8"))
        result_path = seed / "RESULT.json"
        seed_names = input_seed["names"]
        if (sha256(result_path) != verified["result_sha256"]
                or sha256(seed / "INPUT.json") != verified["input_sha256"]
                or input_seed["anchors_sha256"] != sha256(input_file)
                or any(name not in seed_names for name in names)
                or len(seed_names) != len(set(seed_names))):
            raise ValueError("The seed does not identify this model's province and data order")
        old_results = json.loads(result_path.read_text(encoding="utf-8"))["province"]
        wages = np.array([old_results[name]["equivalent_wage"] for name in names]) * args.wage_start_factor
        coordinates = np.stack(np.meshgrid(grid.b, grid.a, indexing="ij"), axis=-1)
        for i, name in enumerate(names):
            path = seed / f"POLICY_{seed_names.index(name):02}.npz"
            if sha256(path) != verified["policy_sha256"][path.name]:
                raise ValueError(f"Hash mismatch: {path}")
            with np.load(path, allow_pickle=False) as old:
                np.testing.assert_array_equal(grid.z, old["z"])
                old_b = old["b"]
                old_values = old["value"]
                clipped = coordinates.copy()
                clipped[...,0] = np.minimum(clipped[...,0], old_b[-1])
                projected = RegularGridInterpolator((old_b, old["a"]), old_values)(clipped)
                if np.any(grid.b > old_b[-1]):
                    tail_slope = (old_values[-1] - old_values[-2])/(old_b[-1] - old_b[-2])
                    a_slopes = RegularGridInterpolator((old["a"],),tail_slope)(grid.a[:,None])
                    projected += np.maximum(grid.b-old_b[-1],0)[:,None,None] * a_slopes[None,:,:]
                value_seeds[i] = projected
            if np.any(np.diff(value_seeds[i], axis=0) <= 0):
                raise ValueError(f"Seed lacks positive liquid slopes: {names[i]}")
    wages = initial_flows.household_budget_wage.copy()
    evaluated = {}
    feedback_rounds = 0

    def residual(rate):
        nonlocal wages, value_seeds, feedback_rounds
        if rate in evaluated:
            return evaluated[rate][0]["capital_residual_share_gdp"]
        try:
            for iteration in range(1, 31):
                if args.max_feedback_rounds is not None and feedback_rounds >= args.max_feedback_rounds:
                    raise RuntimeError("total national wage-feedback round cap reached")
                feedback_rounds += 1
                record = supplied_initial_net_wage_record(
                    context_id="minimal-anchors", province_order=names, net_wages_by_origin=wages,
                    tax_by_destination=payroll_tax_rate, sigma_destination_origin=wedge,
                )
                jobs = [
                    (name, netwage_inputs(record, origin_index=i, r_a=rate, r_b=rb,
                                          expected_context_id=record.context_id, expected_province_order=names),
                     value_seeds[i]) for i, name in enumerate(names)
                ]
                moments, policies = zip(*pool.map(solve_worker, jobs), strict=True)
                value_seeds = [q["value"] for q in policies]

                def collect(key):
                    return np.array([m[key] for m in moments]) * population

                flows = clear_routes(
                    firm_labor_bill=bill, resident_labor_moment=collect("labor_moment"),
                    destination_tax=payroll_tax_rate, disutility=disutility, behavioral_wedge=wedge,
                    frisch_inverse=nu, household_wage_multiplier=np.ones(n),
                )
                wage_error = np.log(flows.household_budget_wage / wages)
                max_wage_error = float(np.max(np.abs(wage_error)))
                log(dict(event="wage_feedback", r_a=rate, iteration=iteration, wage_residual=max_wage_error,
                         capital_supply_share_gdp=float(collect("a").sum() / z_total)))
                if max_wage_error <= 5e-8:
                    break
                wages *= np.exp(args.relaxation * wage_error)
            else:
                raise RuntimeError("equivalent wage feedback reached iteration cap")
        except Exception as error:
            log(dict(event="rejected_rate", r_a=rate, reason=str(error)))
            raise

        capital = (theta * output - taxes) / (rate + args.delta)
        a = collect("a")
        debt = float(collect("b").sum())
        debt_by_region = debt * output / z_total
        gross_loans = collect("borrowing")
        margin = args.borrowing_spread * gross_loans
        payroll_receipts = flows.payroll_tax.sum(axis=1)
        government_purchases = taxes + payroll_receipts - rb * debt_by_region + margin
        investment = args.delta * capital
        goods = output - collect("consumption") - collect("adjustment_cost") - investment - government_purchases
        worksite_labor = flows.bilateral_labor.sum(axis=1)
        productivity = output / (capital ** theta * worksite_labor ** (1-theta))
        produced = productivity * capital**theta * worksite_labor**(1-theta)
        ownership = capital[:, None] / capital.sum() * a[None, :]
        resident_cash = collect("wage_cash")
        current_account = (
            goods + resident_cash - bill + payroll_receipts
            + rate * (a - capital) + rb * (collect("b") - debt_by_region)
        )
        account = dict(
            production_replay_share_gdp=float(np.max(np.abs(produced - output) / output)),
            labor_foc_share_gdp=float(np.max(np.abs(flows.worksite_wage * worksite_labor - bill) / output)),
            capital_foc_share_gdp=float(np.max(np.abs(theta * produced - (rate + args.delta) * capital - taxes) / output)),
            max_province_current_account_share_gdp=float(np.max(np.abs(current_account) / output)),
            portfolio_principal_max_share_gdp=float(np.max(np.abs(ownership.sum(axis=1) - capital) / output)),
            r_a=rate, r_b=rb, borrowing_spread=args.borrowing_spread, wage_residual=max_wage_error,
            home_labor_destination_count=int(np.sum(np.argmax(flows.bilateral_labor,axis=0)==np.arange(n))),
            home_effective_labor_share=float(np.trace(flows.bilateral_labor)/flows.bilateral_labor.sum()),
            gross_payroll_share_gdp=float(flows.gross_payroll.sum()/z_total),
            net_payroll_share_gdp=float(flows.household_cash.sum()/z_total),
            payroll_receipts_share_gdp=float(payroll_receipts.sum()/z_total),
            bank_margin_share_gdp=float(margin.sum()/z_total),
            bank_cash_residual_share_gdp=float(abs((rb+args.borrowing_spread)*gross_loans.sum()
                + rb*debt - rb*collect("deposits").sum() - margin.sum())/z_total),
            household_cash_residual_share_gdp=float(np.max(abs(
                collect("wage_cash") + rate*a + collect("household_liquid_interest")
                - collect("consumption") - collect("adjustment_cost"))/output)),
            weighted_b_lower_mass=float(np.dot(population, [m["b_lower_mass"] for m in moments])/population.sum()),
            max_wage_cash_residual_share_province_gdp=float(
                np.max(np.abs(flows.household_cash.sum(axis=0) - collect("wage_cash")) / output)),
            capital_residual_share_gdp=float((a.sum() - capital.sum()) / z_total),
            goods_residual_share_gdp=float(goods.sum() / z_total),
            intermediary_balance_share_gdp=float((collect("deposits").sum() - collect("borrowing").sum() - debt) / z_total),
            debt_share_gdp=debt / z_total,
            national_consumption_share_gdp=float(collect("consumption").sum() / z_total),
            capital_demand_share_gdp=float(capital.sum() / z_total),
            capital_supply_share_gdp=float(a.sum() / z_total),
            government_purchases_min_share_gdp=float(np.min(government_purchases / output)),
            province=dict(zip(names, [dict(
                m, population_persons=int(population[i] * 100), target_gdp_model=output[i],
                equivalent_wage=wages[i], worksite_wage=flows.worksite_wage[i],
                productive_capital_model=capital[i], labor_at_worksite=worksite_labor[i],
                productivity=productivity[i], government_debt_model=debt_by_region[i],
                government_purchases_model=government_purchases[i], bank_remittance_model=margin[i],
                payroll_withholding_received_model=payroll_receipts[i],
                capital_investment_model=investment[i],
                net_exports_required_model=goods[i],
            ) for i, m in enumerate(moments)], strict=True)),
        )
        evaluated[rate] = account, policies, flows, ownership, goods
        log({key: value for key, value in account.items() if key != "province"} | {"event": "conditional_accounts"})
        return account["capital_residual_share_gdp"]

    try:
        for rate in args.rates:
            residual(rate)
        if args.root:
            brackets = sorted(evaluated)
            bracket = next(((lo, hi) for lo, hi in zip(brackets, brackets[1:])
                            if residual(lo) * residual(hi) <= 0), None)
            if bracket is None:
                raise RuntimeError("the sampled rates do not bracket a capital-market root")
            left, right = bracket
            rate = brentq(residual, left, right, xtol=5e-10, maxiter=28)
            residual(rate)
        else:
            rate = min(evaluated, key=lambda r: abs(residual(r)))
        account, policies, flows, ownership, goods = evaluated[rate]
        for i, saved in enumerate(policies):
            np.savez_compressed(run / f"POLICY_{i:02}.npz", a=grid.a, b=grid.b, z=grid.z, **saved)
        np.savez_compressed(run / "BILATERAL.npz", payroll=flows.household_cash,
                            labor=flows.bilateral_labor, worksite_wage=flows.worksite_wage,
                            gross_payroll=flows.gross_payroll, payroll_withholding=flows.payroll_tax,
                            equity_ownership=ownership, net_exports_required=goods)
        write_json(run / "RESULT.json", dict(account, status="RETURNED", scientific_acceptance=False,
                                            Results=False, REAL_GE=False,
                                            rate_points={str(r): residual(r) for r in evaluated}))
    except Exception as error:
        write_json(run / "ERROR.json", dict(error=repr(error), evaluated_rates=list(evaluated),
                                             launched_feedback_rounds=feedback_rounds))
        raise
    finally:
        pool.shutdown()


if __name__ == "__main__":
    main()
