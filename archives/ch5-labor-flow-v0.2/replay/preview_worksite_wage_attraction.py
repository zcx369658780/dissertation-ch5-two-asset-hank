"""Frozen-household sensitivity to a relative worksite wage in route choice."""
from pathlib import Path
import argparse

import numpy as np
from scipy.special import logsumexp

from preview_relative_disutility import BASE, FIT, SEED, digest, read_json, write_json
from ch5_two_asset_hank.multi_province.worksite_labor import paper_disutility, solve_worksite_labor


def preview():
    fit = read_json(FIT)
    for path, expected in fit["input_sha256"].items():
        if digest(Path(path)) != expected:
            raise ValueError(f"Run-50 input changed: {path}")
    if digest(FIT) != read_json(FIT.parent/"VERIFICATION.json")["output_sha256"][FIT.name]:
        raise ValueError("Run-50 matrix fingerprint mismatch")
    run52 = BASE/"runs/52-corrected-python-disutility/COMPARISON.json"
    comparison = read_json(run52)
    inp = read_json(SEED/"INPUT.json")
    names = inp["names"]
    assert names == fit["origin_and_destination_order"]
    rows = read_json(SEED/"RESULT.json")["province"]
    output = np.array([rows[n]["target_gdp_model"] for n in names])
    pop = np.array([rows[n]["population_persons"]/100 for n in names])
    moment = pop*np.array([rows[n]["labor_moment"] for n in names])
    phi = inp["parameters"]["phi"]
    eta = 1/phi
    tax = np.array(inp["payroll_withholding_by_worksite"])
    wedge = np.array(read_json(BASE/"inputs/POPULATION_GDP_2022.json")["behavior_wedge"])
    psi = paper_disutility(output/pop,0.5)
    bill = (1-inp["settings"]["alpha"])*output
    census = np.array(fit["census_reference"]["census_destination_conditional_share_destination_origin"])
    n = len(names)
    off = ~np.eye(n,dtype=bool)
    js = names.index("江苏")
    with np.load(SEED/"BILATERAL.npz", allow_pickle=False) as saved:
        seed_labor, seed_w = saved["labor"], saved["worksite_wage"]

    def solve(effective_psi):
        return solve_worksite_labor(firm_labor_bill=bill, resident_labor_moment=moment,
                                    destination_tax=tax, disutility=effective_psi, behavioral_wedge=wedge,
                                    frisch_inverse=phi, household_wage_multiplier=np.ones(n))

    def metrics(labor, wage, reference):
        outside = np.where(off,labor,0.)
        shape = outside/outside.sum(axis=0)
        by_worksite = outside.sum(axis=1)
        origin_total = labor.sum(axis=0)
        js_gain = (labor[js] > reference[js]*(1+1e-12)) & off[js]
        return dict(national_external=outside.sum()/labor.sum(),total_relative_41=labor.sum()/seed_labor.sum(),
                    js_external_volume=by_worksite[js],js_share_national_external=by_worksite[js]/outside.sum(),
                    js_worksite_wage=wage[js],js_wage_rank=int(1+np.sum(wage>wage[js])),
                    js_external_volume_rank=int(1+np.sum(by_worksite>by_worksite[js])),
                    origins_sending_more_volume_to_js=[names[i] for i in np.flatnonzero(js_gain)],
                    top_match=int(np.sum(shape.argmax(axis=0)==census.argmax(axis=0))),
                    mean_tv=float(np.abs(shape-census).sum(axis=0).mean()/2),
                    by_residence={name:dict(outside_share=outside[:,i].sum()/origin_total[i],
                                            volume_to_js=outside[js,i],js_share_of_outside=shape[js,i],
                                            top_three=[names[j] for j in np.argsort(-shape[:,i])[:3]])
                                  for i,name in enumerate(names)})

    exact = next(x for x in fit["sensitivities"] if x["assumed_national_outside"]==.2)
    controls = {"common20":np.where(off,comparison["corrected_common_20"]["k"],1.),
                "bilateral20":np.array(exact["coefficient_destination_origin"])}
    results = {}
    for name, access in controls.items():
        psi_base = psi/access**phi
        ref = solve(psi_base)
        ref_w, ref_l = ref.worksite_wage, ref.bilateral_labor
        np.testing.assert_allclose(ref_l[off].sum()/ref_l.sum(),.2,rtol=0,atol=1e-12)
        if name=="bilateral20":
            np.testing.assert_allclose(ref_w,exact["worksite_wage"],rtol=1e-12)
        log_kernel = np.log(moment)[None,:]+eta*np.log((1-tax[:,None]-wedge)/psi_base)
        cases = []
        for delta in (0.,.05,.10,.20):
            # Fixed prices are each control's own cleared prices, so delta=0 is
            # the same baseline for the fixed and endogenous price comparisons.
            fixed = ref_l*(ref_w[:,None]/ref_w[None,:])**delta
            log_w = np.log(ref_w)
            for iteration in range(1,65):
                update = (np.log(bill)-logsumexp(log_kernel-delta*log_w[None,:],axis=1))/(1+eta+delta)
                if np.max(np.abs(update-log_w)) < 1e-14:
                    log_w = update
                    break
                log_w = update
            else:
                raise ValueError("Conditional wage iteration did not converge")
            w = np.exp(log_w)
            log_bonus = delta*(log_w[:,None]-log_w[None,:])
            tested_psi = psi_base*np.exp(-phi*log_bonus)
            f = solve(tested_psi)
            labor = np.exp(log_kernel+eta*log_w[:,None]+log_bonus)
            np.testing.assert_array_equal(tested_psi.diagonal(),psi_base.diagonal())
            errors = dict(route=float(np.max(np.abs(f.bilateral_labor/labor-1))),
                          wage=float(np.max(np.abs(f.worksite_wage/w-1))),
                          bill=float(np.max(np.abs(labor.sum(axis=1)*w/bill-1))),
                          cash=float(np.max(np.abs(f.household_cash/((1-tax[:,None])*w[:,None]*labor)-1))))
            if max(errors.values())>1e-12:
                raise ValueError(errors)
            if delta==0:
                np.testing.assert_allclose(labor,ref_l,rtol=1e-12)
            cases.append(dict(extra_elasticity=delta,iterations=iteration,checks=errors,
                              fixed=metrics(fixed,ref_w,ref_l),cleared=metrics(labor,w,ref_l),
                              worksite_wage=w.tolist(),labor_worksite_residence=labor.tolist()))
        results[name]=cases
    return dict(names=names, phi=phi,seed_jiangsu_wage_rank=int(1+np.sum(seed_w>seed_w[js])),
                input_sha256={str(p):digest(p) for p in (FIT,run52,SEED/"VERIFICATION.json",Path(__file__))},
                reference_common_k=comparison["corrected_common_20"]["k"],cases=results,
                scientific_acceptance=False,Results=False,REAL_GE=False)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output",type=Path)
    path=cli.parse_args().output
    result=preview()
    path.mkdir()
    write_json(path/"SENSITIVITY.json",result)
    for base,cases in result["cases"].items():
        for c in cases:
            m=c["cleared"]
            print(base,c["extra_elasticity"],m["js_wage_rank"],m["js_external_volume_rank"],
                  m["js_share_national_external"],m["js_external_volume"],m["national_external"],
                  m["total_relative_41"],m["top_match"],m["mean_tv"],len(m["origins_sending_more_volume_to_js"]))

