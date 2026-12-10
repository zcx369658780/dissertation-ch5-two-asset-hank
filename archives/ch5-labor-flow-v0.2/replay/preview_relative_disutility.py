"""Replay fitted bilateral labor disutilities from archived resident policies."""
import argparse
from pathlib import Path

import numpy as np

from commuting_access_screen import metrics
from fit_census_labor_access import read_json, digest
from solve_labor_access import write_json
from ch5_two_asset_hank.multi_province.worksite_labor import paper_disutility, solve_worksite_labor


BASE = Path(__file__).resolve().parent
SEED = BASE / "runs/41-national-henan-payroll-test-mesh4"
FIT = BASE / "runs/50-census-bilateral-labor-flow-calibration/FITTED_FLOW_COEFFICIENTS.json"


def relative_error(actual, expected):
    return float(np.max(np.abs(actual / expected - 1)))


def summarize(labor, names, baseline):
    outside = labor.copy()
    np.fill_diagonal(outside, 0)
    exported = outside.sum(axis=0)
    total = labor.sum(axis=0)
    ranks = np.argsort(np.argsort(-exported)) + 1
    by_origin = {}
    for i, name in enumerate(names):
        order = np.argsort(-outside[:, i])[:3]
        by_origin[name] = dict(home=labor[i,i], outside=exported[i], home_share=labor[i,i]/total[i],
                               outside_share=exported[i]/total[i], export_volume_rank=int(ranks[i]),
                               leading_destinations={names[j]: outside[j,i]/exported[i] for j in order})
    return dict(metrics(labor, names), relative_to_weight_one=labor.sum()/baseline.sum(),
                by_residence=by_origin)


def preview():
    fit = read_json(FIT)
    verified = read_json(SEED/"VERIFICATION.json")
    for file, pin in fit["input_sha256"].items():
        if digest(Path(file)) != pin:
            raise ValueError(f"Fit input mismatch: {file}")
    if digest(FIT) != read_json(FIT.parent/"VERIFICATION.json")["output_sha256"][FIT.name]:
        raise ValueError("Fit fingerprint mismatch")
    inp = read_json(SEED/"INPUT.json")
    rows = read_json(SEED/"RESULT.json")["province"]
    anchors = read_json(BASE/"inputs/POPULATION_GDP_2022.json")
    names = inp["names"]
    assert names == fit["origin_and_destination_order"] == [r["province"] for r in anchors["anchors"]]
    nu, gamma = (inp["parameters"][k] for k in ("phi","gamma_c"))
    assert nu == 5 and len(names) == 31
    pop = np.array([r["population"]/100 for r in anchors["anchors"]])
    y = np.array([r["gdp_cny"]/100_000 for r in anchors["anchors"]])
    bill = (1-inp["settings"]["alpha"])*y
    psi0 = paper_disutility(y/pop, 0.5)
    tax = np.array(inp["payroll_withholding_by_worksite"])
    wedge = np.array(anchors["behavior_wedge"])
    moment = []
    for i,name in enumerate(names):
        file = SEED / f"POLICY_{i:02}.npz"
        if digest(file) != verified["policy_sha256"][file.name]:
            raise ValueError(f"Policy mismatch: {name}")
        with np.load(file, allow_pickle=False) as p:
            for axis in ("a","b","z"):
                np.testing.assert_array_equal(p[axis],inp["axes"][axis])
            m = np.sum(p["mass"]*p["z"]**(1+1/nu)*p["consumption"]**(-gamma/nu))
            np.testing.assert_allclose(m, rows[name]["labor_moment"], atol=0, rtol=1e-12)
            moment.append(m*pop[i])
    moment = np.array(moment)
    with np.load(SEED/"BILATERAL.npz", allow_pickle=False) as b:
        w0, labor0, cash0 = b["worksite_wage"], b["labor"], b["payroll"]
    cases = {}
    off = ~np.eye(len(names),dtype=bool)
    for row in [None, *fit["sensitivities"]]:
        target = row["assumed_national_outside"] if row else 0
        a = np.asarray(row["coefficient_destination_origin"]) if row else np.ones_like(psi0)
        assert a.shape == psi0.shape and np.all(np.isfinite(a) & (a > 0))
        np.testing.assert_array_equal(a.diagonal(), 1.)
        psi = psi0 / a**nu
        assert np.all(np.isfinite(psi) & (psi > 0))
        np.testing.assert_array_equal(psi.diagonal(), psi0.diagonal())
        fixed = ((1-tax[:,None]-wedge)*w0[:,None]/psi)**(1/nu)*moment
        f = solve_worksite_labor(firm_labor_bill=bill, resident_labor_moment=moment,
                                 destination_tax=tax, disutility=psi, behavioral_wedge=wedge,
                                 frisch_inverse=nu, household_wage_multiplier=np.ones(len(names)))
        labor = f.bilateral_labor
        expected_w = np.asarray(row["worksite_wage"]) if row else w0
        target_labor = labor0*a*(expected_w/w0)[:,None]**(1/nu)
        checks = dict(fixed_route_error=relative_error(fixed, labor0*a),
                      cleared_route_error=relative_error(labor,target_labor),
                      wage_error=relative_error(f.worksite_wage,expected_w),
                      disutility_inverse_error=relative_error((psi0/psi)**(1/nu),a),
                      firm_foc_error=relative_error(f.worksite_wage*labor.sum(axis=1),bill),
                      net_cash_error=relative_error(f.household_cash,(1-tax[:,None])*f.worksite_wage[:,None]*labor),
                      household_cash_equivalent_error=relative_error(f.household_budget_wage**(1+1/nu)*moment,
                                                                    f.household_cash.sum(axis=0)))
        if row:
            outside = labor.copy()
            np.fill_diagonal(outside,0)
            checks["census_shape_absolute_error"] = float(np.max(np.abs(outside/outside.sum(axis=0) -
                fit["census_reference"]["census_destination_conditional_share_destination_origin"])))
            checks["outside_target_error"] = abs(1-np.trace(labor)/labor.sum()-target)
        else:
            checks["old_cash_error"] = relative_error(f.household_cash,cash0)
        if max(checks.values()) > 1e-11:
            raise ValueError(checks)
        cases[str(target)] = dict(checks=checks, psi_worksite_residence=psi.tolist(),
                                  relative_psi_offdiag_min_median_max=np.quantile(psi[off]/psi0[off],[0,.5,1]).tolist(),
                                  psi_offdiag_min_median_max=np.quantile(psi[off],[0,.5,1]).tolist(),
                                  equivalent_wage_by_resident=f.household_budget_wage.tolist(),
                                  fixed=summarize(fixed,names,labor0), cleared=summarize(labor,names,labor0))
    return dict(provinces=names, phi=nu, fit_sha256=digest(FIT), seed_sha256=digest(SEED/"VERIFICATION.json"),
                anchor_sha256=inp["anchors_sha256"], preview_source_sha256=digest(Path(__file__)),
                cases=cases, scientific_acceptance=False, Results=False, REAL_GE=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("new_directory",type=Path)
    directory = cli.parse_args().new_directory
    data = preview()
    directory.mkdir()
    write_json(directory/"PREVIEW.json",data)
    for key,row in data["cases"].items():
        print(key, row["relative_psi_offdiag_min_median_max"], row["cleared"]["relative_to_weight_one"],
              row["cleared"]["beijing_hebei_tianjin_share"],row["cleared"]["shanghai_cross_main_origin"])

