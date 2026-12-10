"""Screen geographic labor access using the verified uniform-weight steady state."""
import argparse
import json
from pathlib import Path

import numpy as np

from ch5_two_asset_hank.multi_province.worksite_labor import paper_disutility, solve_worksite_labor
from solve_labor_access import sha256, write_json


# Lower-dimensional geographic proxy: land neighbors, including short borders.
# Cross-strait travel has the non-neighbor weight in this sensitivity.
LAND_NEIGHBORS = {
    "北京": "天津 河北",
    "天津": "河北",
    "河北": "辽宁 内蒙古 山西 河南 山东",
    "山西": "内蒙古 陕西 河南",
    "内蒙古": "辽宁 吉林 黑龙江 陕西 宁夏 甘肃",
    "辽宁": "吉林",
    "吉林": "黑龙江",
    "上海": "江苏 浙江",
    "江苏": "浙江 安徽 山东",
    "浙江": "安徽 江西 福建",
    "安徽": "江西 湖北 河南 山东",
    "福建": "江西 广东",
    "江西": "湖北 湖南 广东",
    "山东": "河南",
    "河南": "陕西 湖北",
    "湖北": "湖南 重庆 陕西",
    "湖南": "重庆 贵州 广西 广东",
    "广东": "广西",
    "广西": "贵州 云南",
    "重庆": "陕西 四川 贵州",
    "四川": "陕西 甘肃 青海 西藏 云南 贵州",
    "贵州": "云南",
    "云南": "西藏",
    "西藏": "新疆 青海",
    "陕西": "甘肃 宁夏",
    "甘肃": "宁夏 青海 新疆",
    "青海": "新疆",
}
CANDIDATES = (0.001, 0.0025, 0.005, 0.01, 0.02, 0.04, 0.08, 0.16, 0.32)
BEIJING_REFERENCE = 0.03


def access_matrix(names, neighbor_weight):
    """Use weight 1 locally, lambda for land neighbors and lambda squared otherwise."""
    if not np.isfinite(neighbor_weight) or not 0 < neighbor_weight <= 1:
        raise ValueError("Land-neighbor access must be finite and in (0, 1]")
    index = {name: pos for pos, name in enumerate(names)}
    access = np.full((len(names), len(names)), neighbor_weight**2)
    np.fill_diagonal(access, 1)
    for left, neighbors in LAND_NEIGHBORS.items():
        for right in neighbors.split():
            if left in index and right in index:
                access[index[left], index[right]] = access[index[right], index[left]] = neighbor_weight
    return access


def metrics(labor, names):
    index = {name: pos for pos, name in enumerate(names)}
    origin_share = np.diag(labor) / labor.sum(axis=0)
    beijing = labor[index["北京"]]
    shanghai = labor[index["上海"]].copy()
    shanghai[index["上海"]] = 0
    return dict(
        home_first_count=int(np.count_nonzero(np.diag(labor) > (labor - np.diag(np.diag(labor))).max(axis=0))),
        home_share=float(np.trace(labor) / labor.sum()),
        province_home_share_range=[float(origin_share.min()), float(origin_share.max())],
        total_effective_labor=float(labor.sum()),
        beijing_cross_share=float(1 - beijing[index["北京"]] / beijing.sum()),
        beijing_hebei_tianjin_share=float((beijing[index["河北"]] + beijing[index["天津"]]) / beijing.sum()),
        shanghai_cross_main_origin=names[int(shanghai.argmax())],
        shanghai_jiangsu_share_of_cross=float(shanghai[index["江苏"]] / shanghai.sum()),
    )


def screen(seed):
    base = Path(__file__).resolve().parent
    anchor_path = base / "inputs/POPULATION_GDP_2022.json"
    anchors = json.loads(anchor_path.read_text(encoding="utf-8"))
    inp = json.loads((seed / "INPUT.json").read_text(encoding="utf-8"))
    result = json.loads((seed / "RESULT.json").read_text(encoding="utf-8"))
    verification = json.loads((seed / "VERIFICATION.json").read_text(encoding="utf-8"))
    pins = {key: sha256(seed / key) for key in ("INPUT.json", "RESULT.json", "BILATERAL.npz", "VERIFICATION.json")}
    if (pins["INPUT.json"] != verification["input_sha256"]
        or pins["RESULT.json"] != verification["result_sha256"]
        or pins["BILATERAL.npz"] != verification["policy_sha256"]["BILATERAL.npz"]
        or sha256(anchor_path) != inp["anchors_sha256"]):
        raise ValueError("The frozen inputs do not match the verified steady state")
    names = inp["names"]
    if names != [row["province"] for row in anchors["anchors"]] or len(names) != 31:
        raise ValueError("Screening requires the full national input in anchor order")
    records = [result["province"][name] for name in names]
    pop = np.array([row["population_persons"] for row in records]) / 100
    output = np.array([row["target_gdp_model"] for row in records])
    moment = np.array([row["labor_moment"] for row in records]) * pop
    tax = np.array(inp["payroll_withholding_by_worksite"])
    wedge = np.array(anchors["behavior_wedge"])
    nu = inp["parameters"]["phi"]
    disutility = paper_disutility(output / pop, 0.5)
    coefficient = ((1 - tax[:, None] - wedge) / disutility)**(1 / nu)
    bill = output * (1 - inp["settings"]["alpha"])
    with np.load(seed / "BILATERAL.npz", allow_pickle=False) as store:
        wage = store["worksite_wage"]
        baseline = store["labor"]
    uniform = np.full_like(baseline, inp["settings"]["cross_access_weight"])
    np.fill_diagonal(uniform, 1)
    np.testing.assert_allclose(coefficient * wage[:, None]**(1/nu) * moment * uniform, baseline, rtol=1e-12)
    candidates = []
    for weight in CANDIDATES:
        access = access_matrix(names, weight)
        flows = solve_worksite_labor(
            firm_labor_bill=bill, resident_labor_moment=moment, destination_tax=tax,
            disutility=disutility / access**nu, behavioral_wedge=wedge,
            frisch_inverse=nu, household_wage_multiplier=np.ones(len(names)),
        )
        frozen_prices = metrics(coefficient * wage[:, None]**(1/nu) * moment * access, names)
        cleared_worksite = metrics(flows.bilateral_labor, names)
        candidates.append(dict(
            land_neighbor_weight=weight, other_cross_weight=weight**2,
            fixed_prices=frozen_prices, cleared_worksite=cleared_worksite,
            equivalent_wage_by_resident=flows.household_budget_wage.tolist(),
        ))
    eligible = [row for row in candidates if row["cleared_worksite"]["home_first_count"] == len(names)
                and row["cleared_worksite"]["shanghai_cross_main_origin"] == "江苏"]
    selected = min(eligible, key=lambda row:
                   abs(row["cleared_worksite"]["beijing_hebei_tianjin_share"] - BEIJING_REFERENCE))
    return dict(status="FROZEN_MOMENTS_SCREENED", provinces=names, seed=seed.name, seed_sha256=pins,
                anchor_sha256=inp["anchors_sha256"], screening_source_sha256=sha256(Path(__file__)),
                proxy="land adjacency; positive squared weight for other cross-province pairs",
                criterion="among home-first-all and Jiangsu-first-for-Shanghai candidates, closest to the Beijing 3% scale on Hebei+Tianjin proxy; not a headcount fit",
                beijing_headcount_reference=BEIJING_REFERENCE,
                beijing_source="https://peking.bjd.com.cn/content/s64645a60e4b085a329efd608.html",
                shanghai_source="https://www.shplanning.com.cn/information/detail/id/288.html",
                baseline=metrics(baseline, names), candidates=candidates, selected=selected,
                scientific_acceptance=False, Results=False, REAL_GE=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("seed", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    result = screen(args.seed)
    args.output.mkdir()
    write_json(args.output / "RESULT.json", result)
    for row in result["candidates"]:
        print(row["land_neighbor_weight"], row["cleared_worksite"])
    print("selected", result["selected"]["land_neighbor_weight"])
