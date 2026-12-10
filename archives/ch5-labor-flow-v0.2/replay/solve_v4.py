"""Compute a population/GDP-anchored stationary two-asset economy."""
import argparse
import hashlib
import json
import subprocess
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
from scipy.optimize import brentq
from scipy.interpolate import RegularGridInterpolator

from ch5_two_asset_hank.contracts import AssetGrid, EconomicParams
from ch5_two_asset_hank.kfe import solve_stationary_kfe
from ch5_two_asset_hank.kfe_contract import make_kfe_input
from ch5_two_asset_hank.multi_province.temp31_asset_return_initializer import (
    V010_RESOURCE_CONVENTION,
    temp31_asset_return_initial_arrays,
)
from ch5_two_asset_hank.multi_province.temp31_ha_taxfree_bootstrap import (
    netwage_inputs,
    supplied_initial_net_wage_record,
)
from ch5_two_asset_hank.multi_province.worksite_labor import paper_disutility, solve_worksite_labor
from ch5_two_asset_hank.state_constrained_ha import induced_coordinate_drift, solve_state_constrained_hjb
from ch5_two_asset_hank.temp31_netwage_hjb import Temp31NetWageHJBGrid, Temp31NetWageHJBNumerics


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def asset_grid(data, amax, bmax, mesh):
    a = np.expm1(np.linspace(0.0, np.log1p(amax / 0.5), 64 * mesh + 1)) * 0.5
    b = np.expm1(np.linspace(0.0, np.log1p(bmax / 0.25), 40 * mesh + 1)) * 0.25
    b = np.r_[np.linspace(-2, 0, 8 * mesh + 1)[:-1], b]
    return Temp31NetWageHJBGrid(b, a, data["productivity"], data["productivity_generator"])


class HouseholdSolver:
    def __init__(self, grid, parameters, numerics):
        self.grid = grid
        self.parameters = parameters
        self.numerics = numerics
        self.box = AssetGrid(grid.a, grid.b, grid.z, grid.b[0])
        shape = (grid.b.size, grid.a.size, grid.z.size)
        self.a = np.broadcast_to(grid.a[None, :, None], shape)
        self.b = np.broadcast_to(grid.b[:, None, None], shape)
        self.z = np.broadcast_to(grid.z[None, None, :], shape)
        self.perm = np.arange(np.prod(shape)).reshape(shape, order="F").transpose(1, 0, 2).ravel(order="F")

    def solve(self, inputs, seed):
        r_a, r_b = inputs.r_a, inputs.r_b
        if seed is None:
            seed, _ = temp31_asset_return_initial_arrays(
                dict(rah=r_a, rb=r_b, rb_gap=0, Tt=0), self.grid, self.parameters, inputs,
                resource_convention=V010_RESOURCE_CONVENTION,
            )
        solution = solve_state_constrained_hjb(
            self.grid, self.parameters, inputs, seed, 0, 0, self.numerics,
            allow_zero_asset_entry=True, taper_illiquid_return=False, damp_liquid_updates=True,
        )
        if not solution.converged:
            raise RuntimeError(f"HJB reached {solution.iterations} iterations with residual {solution.residual:g}")
        generator, policy = solution.generator, solution.policy
        canonical = generator[self.perm][:, self.perm]
        distribution = solve_stationary_kfe(
            make_kfe_input(canonical, self.box.shape, np.broadcast_to(
                np.gradient(self.grid.a)[:, None, None] * np.gradient(self.grid.b)[None, :, None], self.box.shape
            )),
            self.box,
        )
        mass = distribution.mass.transpose(1, 0, 2)
        for coordinate, name in ((self.a, "mu_a"), (self.b, "mu_b")):
            induced = induced_coordinate_drift(generator, coordinate.ravel(order="F"))
            np.testing.assert_allclose(induced, policy[name].ravel(order="F"), atol=2e-11, rtol=2e-12)
        c, ell, d, cost = (policy[key] for key in ("consumption", "labor", "transfer", "adjustment_cost"))
        wage_income = inputs.wages[0] * self.z * ell
        np.testing.assert_allclose(r_a * self.a + d, policy["mu_a"], atol=1e-11, rtol=1e-12)
        np.testing.assert_allclose(
            r_b * self.b + wage_income - c - d - cost, policy["mu_b"], atol=1e-11, rtol=1e-12,
        )
        return dict(
            a=float(np.sum(self.a * mass)),
            b=float(np.sum(self.b * mass)),
            deposits=float(np.sum(np.maximum(self.b, 0) * mass)),
            borrowing=float(np.sum(np.maximum(-self.b, 0) * mass)),
            consumption=float(np.sum(c * mass)),
            adjustment_cost=float(np.sum(cost * mass)),
            wage_cash=float(np.sum(wage_income * mass)),
            labor_moment=float(np.sum(self.z ** (1 + 1 / self.parameters.phi)
                                      * c ** (-self.parameters.gamma_c / self.parameters.phi) * mass)),
            drift_a=float(np.sum(policy["mu_a"] * mass)),
            drift_b=float(np.sum(policy["mu_b"] * mass)),
            hjb_residual=solution.residual,
            kfe_residual=distribution.diagnostics.stationarity_sup,
            mass_sum=float(mass.sum()),
            closed_classes=distribution.diagnostics.closed_class_count,
            a_upper_mass=float(mass[:, -1, :].sum()),
            a_zero_mass=float(mass[:, 0, :].sum()),
            b_upper_mass=float(mass[-1, :, :].sum()),
            b_lower_mass=float(mass[0, :, :].sum()),
            iterations=solution.iterations,
        ), dict(value=solution.value, mass=mass, **policy)



def initialize_worker(grid, parameters, numerics):
    global worker_household
    worker_household = HouseholdSolver(grid, parameters, numerics)


def solve_worker(job):
    name, inputs, seed = job
    try:
        return worker_household.solve(inputs, seed)
    except (RuntimeError, ValueError, FloatingPointError) as error:
        raise RuntimeError(f"{name}: {error}") from error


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
    cli.add_argument("--seed-run")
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
    disutility = paper_disutility(output / population, 0.5)
    zeros = np.zeros(n)
    theta = args.alpha
    rb = args.liquid_rate
    bill = (1-theta) * output
    taxes = args.capital_tax * theta * output
    parameters = replace(EconomicParams(**data["household_parameters"]),
                         a_bar=args.entry_scale, rho=args.discount)
    grid = asset_grid(data, args.amax, args.bmax, args.mesh)
    numerics = Temp31NetWageHJBNumerics(args.hjb_step, 3e-9, 400, 1e-12)
    worktree = Path(__import__("ch5_two_asset_hank").__file__).resolve().parents[2]
    run = args.run.resolve()
    if run.parent != (directory / "runs").resolve():
        cli.error("write runs immediately below the route runs directory")
    run.mkdir()
    pool = ProcessPoolExecutor(max_workers=min(n, args.workers), initializer=initialize_worker,
                               initargs=(grid, parameters, numerics))
    write_json(run / "INPUT.json", dict(
        settings=vars(args) | {"run": str(run)}, names=names,
        anchors_sha256=sha256(input_file), runner_sha256=sha256(Path(__file__)),
        source_head=subprocess.check_output(["git", "-C", str(worktree), "rev-parse", "HEAD"], text=True).strip(),
        seed_verification_sha256=sha256(Path(args.seed_run) / "VERIFICATION.json") if args.seed_run else None,
        model_sha256={str(file.relative_to(worktree)): sha256(file)
                      for file in sorted((worktree / "src/ch5_two_asset_hank").rglob("*.py"))},
        parameters=asdict(parameters), numerics=asdict(numerics),
        axes={axis: getattr(grid, axis).tolist() for axis in ("a", "b", "z")},
        fiscal_rule="stationary national debt held through an intermediary; fixed tax on capital rental; government purchases remaining revenue",
        closed_country=True, local_price_numeraire=1, scientific_acceptance=False, Results=False, REAL_GE=False,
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
        if (sha256(result_path) != verified["result_sha256"] or input_seed["names"] != list(names)
                or input_seed["anchors_sha256"] != sha256(input_file)):
            raise ValueError("The seed does not identify this model's province and data order")
        old_results = json.loads(result_path.read_text(encoding="utf-8"))["province"]
        wages = np.array([old_results[name]["equivalent_wage"] for name in names]) * args.wage_start_factor
        coordinates = np.stack(np.meshgrid(grid.b, grid.a, indexing="ij"), axis=-1)
        for i in range(n):
            path = seed / f"POLICY_{i:02}.npz"
            if sha256(path) != verified["policy_sha256"][path.name]:
                raise ValueError(f"Hash mismatch: {path}")
            with np.load(path, allow_pickle=False) as old:
                np.testing.assert_array_equal(grid.z, old["z"])
                value_seeds[i] = RegularGridInterpolator((old["b"], old["a"]), old["value"])(coordinates)
            if np.any(np.diff(value_seeds[i], axis=0) <= 0):
                raise ValueError(f"Seed lacks positive liquid slopes: {names[i]}")
    evaluated = {}

    def residual(rate):
        nonlocal wages, value_seeds
        if rate in evaluated:
            return evaluated[rate][0]["capital_residual_share_gdp"]
        try:
            for iteration in range(1, 31):
                record = supplied_initial_net_wage_record(
                    context_id="minimal-anchors", province_order=names, net_wages_by_origin=wages,
                    tax_by_destination=zeros, sigma_destination_origin=wedge,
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

                flows = solve_worksite_labor(
                    firm_labor_bill=bill, resident_labor_moment=collect("labor_moment"),
                    destination_tax=zeros, disutility=disutility, behavioral_wedge=wedge,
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
        government_purchases = taxes - rb * debt_by_region
        investment = args.delta * capital
        goods = output - collect("consumption") - collect("adjustment_cost") - investment - government_purchases
        worksite_labor = flows.bilateral_labor.sum(axis=1)
        productivity = output / (capital ** theta * worksite_labor ** (1-theta))
        produced = productivity * capital**theta * worksite_labor**(1-theta)
        ownership = capital[:, None] / capital.sum() * a[None, :]
        resident_cash = collect("wage_cash")
        current_account = goods + resident_cash - bill + rate * (a - capital) + rb * (collect("b") - debt_by_region)
        account = dict(
            production_replay_share_gdp=float(np.max(np.abs(produced - output) / output)),
            labor_foc_share_gdp=float(np.max(np.abs(flows.worksite_wage * worksite_labor - bill) / output)),
            capital_foc_share_gdp=float(np.max(np.abs(theta * produced - (rate + args.delta) * capital - taxes) / output)),
            max_province_current_account_share_gdp=float(np.max(np.abs(current_account) / output)),
            portfolio_principal_max_share_gdp=float(np.max(np.abs(ownership.sum(axis=1) - capital) / output)),
            r_a=rate, r_b=rb, wage_residual=max_wage_error,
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
                government_purchases_model=government_purchases[i], capital_investment_model=investment[i],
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
                            equity_ownership=ownership, net_exports_required=goods)
        write_json(run / "RESULT.json", dict(account, status="RETURNED", scientific_acceptance=False,
                                            Results=False, REAL_GE=False,
                                            rate_points={str(r): residual(r) for r in evaluated}))
    except Exception as error:
        write_json(run / "ERROR.json", dict(error=repr(error), evaluated_rates=list(evaluated)))
        raise
    finally:
        pool.shutdown()


if __name__ == "__main__":
    main()

