"""Summarize verified national labor and asset changes for the geographic access run."""
import argparse
import json
from pathlib import Path

import numpy as np

from commuting_access_screen import metrics
from solve_labor_access import sha256, write_json


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def summary(directory):
    facts = {name: sha256(directory / name) for name in (
        "INPUT.json", "RESULT.json", "BILATERAL.npz", "VERIFICATION.json", "BOUNDARY_AUDIT.json",
    )}
    inp = read(directory / "INPUT.json")
    result = read(directory / "RESULT.json")
    verified = read(directory / "VERIFICATION.json")
    boundary = read(directory / "BOUNDARY_AUDIT.json")
    if (facts["INPUT.json"] != verified["input_sha256"]
            or facts["RESULT.json"] != verified["result_sha256"]
            or facts["BILATERAL.npz"] != verified["policy_sha256"]["BILATERAL.npz"]
            or facts["VERIFICATION.json"] != boundary["verification_sha256"]
            or facts["RESULT.json"] != boundary["result_sha256"]):
        raise ValueError("Run, verification and boundary receipts do not match")
    names = inp["names"]
    if verified["provinces"] != 31 or boundary["provinces"] != 31 or len(names) != 31:
        raise ValueError("Comparison requires 31 verified provinces")
    with np.load(directory / "BILATERAL.npz", allow_pickle=False) as arrays:
        labor = arrays["labor"]
    rows = [result["province"][name] for name in names]
    population = np.array([row["population_persons"] for row in rows])
    a_means = np.array([row["a"] for row in rows])
    b_means = np.array([row["b"] for row in rows])
    a_limits = inp["axes"]["a"]
    b_limits = inp["axes"]["b"]
    asset_statistics = dict(
        a_t_trillion_cny=float(a_means @ population / 1e9),
        b_t_trillion_cny=float(b_means @ population / 1e9),
        per_province_a_mean_range_model=[float(a_means.min()), float(a_means.max())],
        per_province_b_mean_range_model=[float(b_means.min()), float(b_means.max())],
        provinces_with_both_asset_means_interior=int(np.count_nonzero(
            (a_means > a_limits[0]) & (a_means < a_limits[-1])
            & (b_means > b_limits[0]) & (b_means < b_limits[-1]))),
        population_weighted_liquid_lower_mass=boundary["edge_summary"]["liquid_lower"]["population_weighted_mass"],
        max_liquid_upper_mass=boundary["edge_summary"]["liquid_upper"]["max_mass"],
        max_illiquid_upper_mass=boundary["edge_summary"]["illiquid_upper"]["max_mass"],
        max_illiquid_upper_wealth_share=boundary["edge_summary"]["illiquid_upper"]["max_share_of_illiquid_wealth"],
        max_outward_drift=max(row["max_outward_drift"] for row in boundary["edge_summary"].values()),
    )
    stats = metrics(labor, names)
    assert stats["home_first_count"] == len(verified["home_first_provinces"])
    np.testing.assert_allclose(stats["home_share"], verified["home_effective_labor_share"], atol=1e-12)
    stats["effective_labor_local"] = float(np.trace(labor))
    stats["effective_labor_cross"] = float(labor.sum() - np.trace(labor))
    stats["effective_labor_per_resident_scaled"] = float(labor.sum() * 100 / population.sum())
    rank = {}
    for worksite in ("北京", "上海"):
        j = names.index(worksite)
        share = labor[j] / labor[j].sum()
        rank[worksite] = {names[i]: float(share[i]) for i in np.argsort(share)[::-1][:5]}
    stats["top_five_worksite_origin_shares"] = rank
    return dict(run=directory.name, sha256=facts, labor=stats, assets=asset_statistics,
                r_a=result["r_a"], wage_bounds=boundary["price_diagnostics"],
                markets=verified["max_relative_market_residuals"], household=verified["household_maxima"])


def compare(baseline, treatment):
    base, new = summary(baseline), summary(treatment)
    b, a = base["labor"], new["labor"]
    changes = {key: a[key] / b[key] - 1 for key in (
        "total_effective_labor", "effective_labor_local", "effective_labor_cross",
    )}
    return dict(status="VERIFIED_FINITE_GRID_ACCESS_COMPARISON", baseline=base, tested=new,
                relative_labor_changes=changes, scientific_acceptance=False, Results=False, REAL_GE=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("baseline", type=Path)
    cli.add_argument("treatment", type=Path)
    args = cli.parse_args()
    report = compare(args.baseline, args.treatment)
    write_json(args.treatment / "ACCESS_COMPARISON.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
