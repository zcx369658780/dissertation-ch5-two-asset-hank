"""Fit census destination patterns in the preserved labor equation at frozen household moments."""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

import numpy as np
from scipy.optimize import brentq
from scipy.special import logsumexp

from ch5_two_asset_hank.multi_province.worksite_labor import paper_disutility, solve_worksite_labor
from extract_census_2020_od import SOURCE_SHA256, checks


POPULATION_PDF_SHA256 = "918cf486046a7d7f1023256dc6dc92b3707a02112f55af7716c3cf18b8bd6bcd"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def provincial_population(path, names):
    if digest(path) != POPULATION_PDF_SHA256:
        raise ValueError("Population source differs from the inspected census release")
    text = subprocess.check_output(["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"],
                                   encoding="utf-8")
    rows = {}
    for line in text.splitlines():
        match = re.fullmatch(r"\s*([一-鿿 ]+?)\s+([0-9]{7,9})\s+[0-9.]+\s+[0-9.]+\s*", line)
        if match:
            province, population = match.groups()
            rows[province.replace(" ", "")] = int(population)
    if list(rows) != names or sum(rows.values()) != 1_409_778_724:
        raise ValueError("Province order or population total differs from the census table")
    return np.array([rows[name] for name in names])


def aggregate_out_share(matrix):
    return float(1 - np.trace(matrix) / matrix.sum())


def model_from_od(counts, run, route, names):
    seed = route / "runs/41-national-henan-payroll-test-mesh4"
    anchor_path = route / "inputs/POPULATION_GDP_2022.json"
    inp, result, verified, anchors = (
        read_json(path) for path in (seed/"INPUT.json", seed/"RESULT.json",
                                     seed/"VERIFICATION.json", anchor_path)
    )
    matrix_path = seed/"BILATERAL.npz"
    if (inp["names"] != names or [row["province"] for row in anchors["anchors"]] != names
            or digest(seed/"INPUT.json") != verified["input_sha256"]
            or digest(seed/"RESULT.json") != verified["result_sha256"]
            or digest(matrix_path) != verified["policy_sha256"][matrix_path.name]
            or digest(anchor_path) != inp["anchors_sha256"]):
        raise ValueError("The model input order or fingerprints do not match")
    rows = result["province"]
    pop22 = np.array([rows[name]["population_persons"] for name in names])/100
    output = np.array([rows[name]["target_gdp_model"] for name in names])
    moment = pop22 * np.array([rows[name]["labor_moment"] for name in names])
    n = len(names)
    bill = output * (1-inp["settings"]["alpha"])
    nu = inp["parameters"]["phi"]
    eta = 1/nu
    if not 0 < eta < 1:
        raise ValueError("The wage inversion requires a contraction in log wages")
    distance_wedge = np.array(anchors["behavior_wedge"])
    tax = np.array(inp["payroll_withholding_by_worksite"])
    phi = paper_disutility(output/pop22, 0.5)
    kernel = ((1-tax[:,None]-distance_wedge)/phi)**eta * moment
    with np.load(matrix_path, allow_pickle=False) as stored:
        base_labor, base_wages = stored["labor"], stored["worksite_wage"]
    np.testing.assert_allclose(kernel * base_wages[:,None]**eta,base_labor,rtol=1e-12)
    old_offdiag = base_labor.copy()
    np.fill_diagonal(old_offdiag,0)
    old_share = old_offdiag / old_offdiag.sum(axis=0)
    outward = counts.sum(axis=0)
    census_share = counts / outward
    pop_path = run/"POPULATION_COMMUNIQUE_3_NBS.pdf"
    pop20 = provincial_population(pop_path,names)
    intensity = outward/pop20
    original_home = np.diag(kernel)

    def inverse(odds, shape):
        # Desired bilateral cross labor is donor i's internal labor times
        # donor i's odds times the conditional destination share.
        required = shape * odds * original_home
        np.fill_diagonal(required, original_home)
        log_required = np.log(required)
        log_w = np.log(base_wages)
        for iteration in range(1,121):
            new = np.log(bill) - logsumexp(log_required + eta*log_w,axis=1)
            if np.max(np.abs(new-log_w)) <= 3e-14:
                log_w = new
                break
            log_w = new
        else:
            raise RuntimeError("The conditional worksite wage inversion failed")
        flows = required * np.exp(eta*log_w)
        return flows, np.exp(log_w), iteration

    def summarize(matrix):
        home = np.diag(matrix)
        source_total = matrix.sum(axis=0)
        outside = matrix.copy()
        np.fill_diagonal(outside,0)
        return dict(
            national_outside=aggregate_out_share(matrix),
            total_effective_labor=float(matrix.sum()),
            origin_outside=(1-home/source_total).tolist(),
            origin_outside_volume=outside.sum(axis=0).tolist(),
            top_three_destinations=[[names[j] for j in np.argsort(-outside[:,i])[:3]]
                                    for i in range(n)],
        )

    def fit(national_target, census_weight=1.0):
        shape = census_weight*census_share + (1-census_weight)*old_share
        def gap(log_scale):
            flows, _, _ = inverse(np.exp(log_scale)*intensity,shape)
            return aggregate_out_share(flows)-national_target

        scale = float(np.exp(brentq(gap,-25,20,xtol=1e-13)))
        odds = scale*intensity
        target, wage, iterations = inverse(odds,shape)
        coefficient = target/(kernel*wage[:,None]**eta)
        np.fill_diagonal(coefficient,1)
        if np.any(coefficient <= 0) or np.any(coefficient > 1):
            raise ValueError("The cellwise inverse is outside the existing access multiplier domain")

        # Forward replay uses the existing worksite rule, independently of
        # the conditional inverse above.
        replay = solve_worksite_labor(
            firm_labor_bill=bill, resident_labor_moment=moment, destination_tax=tax,
            disutility=phi/coefficient**nu, behavioral_wedge=distance_wedge,
            frisch_inverse=nu, household_wage_multiplier=np.ones(n),
        )
        np.testing.assert_allclose(replay.bilateral_labor,target,rtol=1e-12)
        np.testing.assert_allclose(replay.worksite_wage,wage,rtol=1e-12)
        worksite_error = float(np.max(np.abs(wage*target.sum(axis=1)/bill - 1)))
        np.testing.assert_allclose(aggregate_out_share(replay.bilateral_labor),national_target,atol=1e-12)
        fixed = kernel*coefficient*base_wages[:,None]**eta
        nonlocal_only = replay.bilateral_labor.copy()
        np.fill_diagonal(nonlocal_only,0)
        replay_shape = nonlocal_only/nonlocal_only.sum(axis=0)
        np.testing.assert_allclose(replay_shape,shape,atol=1e-13)
        shape_tv = abs(replay_shape-census_share).sum(axis=0)/2
        ordered = np.sort(nonlocal_only,axis=0)
        robust_count = int(np.sum(ordered[-1]/ordered[-2] > (1.1/0.9)**eta))
        offdiag = coefficient[~np.eye(n,dtype=bool)]
        return dict(
            assumed_national_outside=national_target, census_destination_weight=census_weight,
            origin_intensity_scale=scale, conditional_inverse_iterations=iterations,
            coefficient_destination_origin=coefficient.tolist(),
            coefficient_off_diagonal_min=float(offdiag.min()),
            coefficient_off_diagonal_median=float(np.median(offdiag)),
            coefficient_off_diagonal_max=float(offdiag.max()),
            worksite_wage=wage.tolist(), wage_bill_max_relative_error=worksite_error,
            forward_labor_max_relative_error=float(np.max(np.abs(replay.bilateral_labor/target - 1))),
            conditional_destination_shares_max_absolute_error=float(np.max(np.abs(replay_shape-shape))),
            census_average_total_variation=float(np.mean(shape_tv)),
            census_max_total_variation=float(np.max(shape_tv)),
            robust_top_destination_count_under_independent_10pct_wage_moves=robust_count,
            fixed_prices=summarize(fixed), cleared_worksite=summarize(replay.bilateral_labor),
        )

    sensitivities = [fit(target) for target in (0.10,0.20,0.30)]
    shrinkage = fit(0.20,census_weight=0.8)
    main = sensitivities[1]
    top_count = sum(x[0]==y[0] for x,y in zip(main["cleared_worksite"]["top_three_destinations"],
                                           shrinkage["cleared_worksite"]["top_three_destinations"],strict=True))
    model_source = Path(__import__("ch5_two_asset_hank").__file__).parent/"multi_province/worksite_labor.py"
    relative = "src/ch5_two_asset_hank/multi_province/worksite_labor.py"
    existing_hash = next(pin for name,pin in inp["model_sha256"].items() if name.replace(chr(92),"/")==relative)
    if digest(model_source) != existing_hash:
        raise ValueError("Worksite code differs from the seed source")
    inputs = [anchor_path, seed/"INPUT.json", seed/"RESULT.json", seed/"VERIFICATION.json", matrix_path,
              run/"A0703_SOURCE_NBS.jpg", run/"CENSUS_7_3_COUNT_CUBE.npy",pop_path,Path(__file__),
              Path(__file__).parent/"extract_census_2020_od.py",model_source]
    return dict(
        status="CENSUS_STOCK_PROXY_WORKSITE_REPLAY",
        origin_and_destination_order=names,
        input_sha256={str(p):digest(p) for p in inputs},
        source_head=inp["source_head"],
        census_reference=dict(
            table_7_3="https://www.stats.gov.cn/sj/pcsj/rkpc/7rp/zk/html/A0703.jpg",
            population_table_3_1="https://www.stats.gov.cn/sj/pcsj/rkpc/7rp/zk/html/fu03c.pdf",
            people_destination_origin=counts.tolist(), people_by_origin=outward.tolist(),
            resident_population_2020=pop20.tolist(),
            hukou_outflow_stock_per_resident_as_intensity=intensity.tolist(),
            census_destination_conditional_share_destination_origin=census_share.tolist(),
        ),
        old_python=summarize(base_labor), frisch_elasticity=eta,
        candidate_assumed_scale=0.20, sensitivities=sensitivities, old_route_mix_sensitivity=shrinkage,
        unchanged_top_destination_count_with_20pct_old_route_mix=top_count,
        empirical_effective_labor_identified=False, scientific_acceptance=False, Results=False, REAL_GE=False,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("run",type=Path)
    args=cli.parse_args()
    run=args.run.resolve()
    route=Path(__file__).resolve().parent
    raw=run/"A0703_SOURCE_NBS.jpg"
    if digest(raw)!=SOURCE_SHA256:
        raise ValueError("Census image digest mismatch")
    cube=np.load(run/"CENSUS_7_3_COUNT_CUBE.npy",allow_pickle=False)
    if cube.shape!=(32,32,3) or not checks(cube) or int(cube[0,0,0])!=124_837_153:
        raise ValueError("The census matrix does not match printed totals")
    counts=cube[1:,1:,0]
    # Matched against the printed row and column headers.
    names="北京 天津 河北 山西 内蒙古 辽宁 吉林 黑龙江 上海 江苏 浙江 安徽 福建 江西 山东 河南 湖北 湖南 广东 广西 海南 重庆 四川 贵州 云南 西藏 陕西 甘肃 青海 宁夏 新疆".split()
    if not np.all(counts[~np.eye(len(names),dtype=bool)]>0):
        raise ValueError("An off-diagonal cell is empty")
    result=model_from_od(counts,run,route,names)
    with (run/"FITTED_FLOW_COEFFICIENTS.json").open("x",encoding="utf-8") as stream:
        json.dump(result,stream,ensure_ascii=False,indent=2,allow_nan=False)
        stream.write("\n")
    for case in result["sensitivities"]:
        a=case["cleared_worksite"]
        print(case["assumed_national_outside"],min(a["origin_outside"]),max(a["origin_outside"]),
              case["coefficient_off_diagonal_min"],case["coefficient_off_diagonal_median"],
              case["coefficient_off_diagonal_max"],case["wage_bill_max_relative_error"])
