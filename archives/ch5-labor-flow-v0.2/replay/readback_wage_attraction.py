"""Read a verified national wage-attraction run and compare at its final household moments."""
import argparse
from pathlib import Path

import numpy as np

from compare_commuting_access import summary
from preview_relative_disutility import BASE, FIT, SEED, read_json, summarize
from solve_labor_access import sha256, write_json
from ch5_two_asset_hank.multi_province.worksite_labor import paper_disutility, solve_worksite_labor


def inspect(run):
    audited = summary(run)
    inp = read_json(run/"INPUT.json")
    rows = read_json(run/"RESULT.json")["province"]
    names = inp["names"]
    nu, ga = inp["parameters"]["phi"], inp["parameters"]["gamma_c"]
    checks = read_json(run/"VERIFICATION.json")
    pop = np.array([rows[n]["population_persons"]/100 for n in names])
    y = np.array([rows[n]["target_gdp_model"] for n in names])
    moments, assets = [], {}
    for i,n in enumerate(names):
        path = run/f"POLICY_{i:02}.npz"
        if sha256(path)!=checks["policy_sha256"][path.name]:
            raise ValueError(f"Policy mismatch: {n}")
        with np.load(path, allow_pickle=False) as p:
            mass = p["mass"]
            b, a = p["b"][:,None,None], p["a"][None,:,None]
            moments.append(pop[i]*np.sum(mass*p["z"]**(1+1/nu)*p["consumption"]**(-ga/nu)))
            bt, aht = np.sum(mass*b), np.sum(mass*a)
            np.testing.assert_allclose([bt,aht],[rows[n]["b"],rows[n]["a"]],rtol=1e-12,atol=2e-10)
            assets[n] = dict(bt_mean=float(bt),aht_mean=float(aht),
                             bt_trillion=float(bt*pop[i]/1e7),aht_trillion=float(aht*pop[i]/1e7),
                             bt_upper_half_positive_principal=float(np.sum(mass*b*(b>=b.max()/2))/np.sum(mass*np.maximum(b,0))),
                             aht_upper_half_principal=float(np.sum(mass*a*(a>=a.max()/2))/aht))
    for key,label in (("bt_trillion","b_t_trillion_cny"),("aht_trillion","a_t_trillion_cny")):
        np.testing.assert_allclose(sum(x[key] for x in assets.values()),audited["assets"][label],rtol=1e-12)
    fit=read_json(FIT)
    access=np.array(inp["route_access_matrix"])
    with np.load(SEED/"BILATERAL.npz",allow_pickle=False) as b:
        base41=b["labor"]
    wage0=solve_worksite_labor(firm_labor_bill=(1-inp["settings"]["alpha"])*y,
        resident_labor_moment=np.array(moments),destination_tax=np.array(inp["payroll_withholding_by_worksite"]),
        disutility=paper_disutility(y/pop,.5)/access**nu,
        behavioral_wedge=np.array(read_json(BASE/"inputs/POPULATION_GDP_2022.json")["behavior_wedge"]),
        frisch_inverse=nu,household_wage_multiplier=np.ones(len(names)))
    with np.load(run/"BILATERAL.npz",allow_pickle=False) as b:
        labor=b["labor"]
    actual=summarize(labor,names,base41)
    census=np.asarray(fit["census_reference"]["census_destination_conditional_share_destination_origin"])
    outside=np.where(np.eye(len(names),dtype=bool),0,labor)
    matches=np.argmax(outside,axis=0)==np.argmax(census,axis=0)
    js=names.index("江苏")
    ext=np.arange(len(names))!=js
    def js_stats(matrix):
        off=matrix.copy()
        np.fill_diagonal(off,0)
        return dict(inflow=off[js].sum(),share=off[js].sum()/off.sum(),
                    rank=int(1+np.sum(off.sum(axis=1)>off[js].sum())))
    ref,new=js_stats(wage0.bilateral_labor),js_stats(labor)
    return dict(verified_run=audited,source_sha256=sha256(Path(__file__)),
                by_resident_assets=assets,full_solution_labor=actual,
                frozen_final_moments_zero_extra_elasticity=summarize(wage0.bilateral_labor,names,base41),
                js_at_final_moments=dict(with_wage_term=new,without_wage_term=ref,
                    volume_change=new["inflow"]/ref["inflow"]-1,
                    source_count_increasing=int(np.count_nonzero(labor[js,ext]>wage0.bilateral_labor[js,ext]))),
                top_census_matches=int(matches.sum()),mismatches=[n for n,m in zip(names,matches) if not m],
                total_variation_mean=(abs(outside/outside.sum(axis=0)-census).sum(axis=0)/2).mean(),
                scientific_acceptance=False,Results=False,REAL_GE=False)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("run",type=Path)
    run=cli.parse_args().run
    write_json(run/"LABOR_ASSET_READBACK.json",inspect(run))

