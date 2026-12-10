"""Compare the GDP-based labor disutility correction at frozen run-41 moments."""
from pathlib import Path
import argparse

import numpy as np
from scipy.optimize import brentq

from preview_relative_disutility import BASE, FIT, SEED, read_json, digest, write_json
from ch5_two_asset_hank.multi_province.worksite_labor import paper_disutility, solve_worksite_labor


def compare():
    fit = read_json(FIT)
    for path, pin in fit["input_sha256"].items():
        if digest(Path(path)) != pin:
            raise ValueError(f"Input changed: {path}")
    if digest(FIT) != read_json(FIT.parent/"VERIFICATION.json")["output_sha256"][FIT.name]:
        raise ValueError("Fit fingerprint changed")
    inp = read_json(SEED/"INPUT.json")
    names = inp["names"]
    assert names == fit["origin_and_destination_order"]
    by_name = read_json(SEED/"RESULT.json")["province"]
    rows = [by_name[n] for n in names]
    output = np.array([r["target_gdp_model"] for r in rows])
    pop = np.array([r["population_persons"]/100 for r in rows])
    moment = pop*np.array([r["labor_moment"] for r in rows])
    bill = (1-inp["settings"]["alpha"])*output
    tax = np.array(inp["payroll_withholding_by_worksite"])
    wedge = np.array(read_json(BASE/"inputs/POPULATION_GDP_2022.json")["behavior_wedge"])
    nu = inp["parameters"]["phi"]
    assert nu == 5
    n = len(names)
    off = ~np.eye(n,dtype=bool)
    census = np.asarray(fit["census_reference"]["census_destination_conditional_share_destination_origin"])
    with np.load(SEED/"BILATERAL.npz",allow_pickle=False) as b:
        old_w, old_l = b["worksite_wage"], b["labor"]
    def clear(psi, a):
        return solve_worksite_labor(firm_labor_bill=bill, resident_labor_moment=moment,
                                    destination_tax=tax, disutility=psi/a**nu, behavioral_wedge=wedge,
                                    frisch_inverse=nu, household_wage_multiplier=np.ones(n))

    def summary(labor):
        outside = np.where(off,labor,0)
        shares = outside/outside.sum(axis=0)
        return dict(outside_share=float(outside.sum()/labor.sum()),
                    total_vs_41=float(labor.sum()/old_l.sum()),
                    top_matches=int(np.sum(shares.argmax(axis=0)==census.argmax(axis=0))),
                    origin_equal_weight_mean_total_variation=float(np.abs(shares-census).sum(axis=0).mean()/2),
                    by_resident={name: dict(outside_share=float(outside[:,i].sum()/labor[:,i].sum()),
                                            first_destination=names[int(np.argmax(shares[:,i]))])
                                 for i,name in enumerate(names)})
    def candidate(psi, a):
        f = clear(psi,a)
        np.testing.assert_allclose(f.bilateral_labor.sum(axis=1)*f.worksite_wage,bill,atol=0,rtol=1e-12)
        np.testing.assert_allclose(f.household_cash,(1-tax[:,None])*f.gross_payroll,atol=0,rtol=1e-13)
        fixed = (old_w[:,None]*(1-tax[:,None]-wedge)/psi)**(1/nu)*moment*a
        np.testing.assert_allclose(fixed*(f.worksite_wage/old_w)[:,None]**(1/nu),f.bilateral_labor,
                                   atol=0,rtol=1e-12)
        return dict(fixed=summary(fixed),cleared=summary(f.bilateral_labor))
    def common(psi):
        def gap(k):
            labor = clear(psi,np.where(off,k,1.)).bilateral_labor
            return labor[off].sum()/labor.sum()-.2
        k = brentq(gap,1e-5,1.,xtol=1e-14)
        return dict(k=k,relative_disutility=k**(-nu),**candidate(psi,np.where(off,k,1.)))
    gdp = output/pop
    psi = paper_disutility(gdp,.5)
    np.testing.assert_allclose(clear(psi,1.).bilateral_labor,old_l,rtol=1e-12,atol=0)
    old_index=output/np.array([r["labor_at_worksite"] for r in rows])
    old_psi=1+.3*(old_index[:,None]-old_index)/(old_index[:,None]+old_index)
    scan=[]
    for beta in np.r_[np.arange(100)/100,.999999]:
        test=paper_disutility(gdp,beta)
        raw=candidate(test,1.)
        scaled=common(test)
        scan.append(dict(beta=float(beta),raw_outside=raw["cleared"]["outside_share"],
                         common_top_matches=scaled["cleared"]["top_matches"],
                         common_mean_tv=scaled["cleared"]["origin_equal_weight_mean_total_variation"]))
    # With unit diagonal, increasing any off-diagonal coefficient raises
    # total worksite labor and lowers home labor at that worksite after clearing.
    # Cellwise maximal psi across beta in [0,1] gives a conservative share floor.
    ratio=(gdp[:,None]-gdp)/(gdp[:,None]+gdp)
    floor=candidate(np.maximum(1.,1-ratio),1.)["cleared"]["outside_share"]
    ref=next(c for c in fit["sensitivities"] if c["assumed_national_outside"]==.2)
    replay=candidate(psi,np.array(ref["coefficient_destination_origin"]))
    np.testing.assert_allclose(replay["cleared"]["outside_share"],.2,atol=1e-13,rtol=0)
    return dict(source_head=inp["source_head"],fit_sha256=digest(FIT),
                runner_sha256=digest(Path(__file__)),phi=nu,
                old_formula_same_tax=candidate(old_psi,1.),corrected=candidate(psi,1.),
                corrected_common_20=common(psi), corrected_bilateral_20=replay,
                corrected_psi_range=[float(psi.min()),float(psi.max())],
                raw_outside_analytic_lower_bound=floor,beta_scan=scan,
                scientific_acceptance=False,Results=False,REAL_GE=False)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_directory",type=Path)
    dest=parser.parse_args().new_directory
    result=compare()
    dest.mkdir()
    write_json(dest/"COMPARISON.json",result)
    for name in ("old_formula_same_tax","corrected","corrected_common_20","corrected_bilateral_20"):
        row=result[name]["cleared"]
        print(name,{k:v for k,v in row.items() if k!="by_resident"},
              [row["by_resident"][n] for n in ("河南","山东")])
    print("beta scan",result["raw_outside_analytic_lower_bound"],
          [(k,min(r[k] for r in result["beta_scan"]),max(r[k] for r in result["beta_scan"]))
           for k in ("raw_outside","common_top_matches","common_mean_tv")])

