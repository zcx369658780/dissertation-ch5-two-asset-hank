"""Check all four asset edges using the replayed stationary policies and mass."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np


MASS_TOLERANCE = 1e-12
DRIFT_TOLERANCE = 1e-10
EDGES = (
    ("liquid_lower", "b", 0, 0, -1, "b_lower_mass"),
    ("liquid_upper", "b", 0, -1, 1, "b_upper_mass"),
    ("illiquid_zero", "a", 1, 0, -1, "a_zero_mass"),
    ("illiquid_upper", "a", 1, -1, 1, "a_upper_mass"),
)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect(directory):
    inputs = read(directory / "INPUT.json")
    verified = read(directory / "VERIFICATION.json")
    result_path = directory / "RESULT.json"
    result = read(result_path)
    if (verified["status"] != "FINITE_GRID_EQUILIBRIUM_REPLAYED"
            or verified["provinces"] != 31
            or verified["result_sha256"] != digest(result_path)
            or verified["input_sha256"] != digest(directory / "INPUT.json")
            or set(inputs["names"]) != set(result["province"])
            or len(inputs["names"]) != 31):
        raise ValueError("A verified 31-province solution is required")

    province = {}
    rows = []
    pop = []
    for index, name in enumerate(inputs["names"]):
        file = directory / f"POLICY_{index:02}.npz"
        if digest(file) != verified["policy_sha256"][file.name]:
            raise ValueError(f"Policy file fingerprint differs for {name}")
        statistics = result["province"][name]
        if statistics["closed_classes"] != 1:
            raise ValueError(f"Stationary distribution is not unique for {name}")
        pop.append(statistics["population_persons"])
        with np.load(file, allow_pickle=False) as saved:
            b, a, mass = (saved[key] for key in ("b", "a", "mass"))
            drifts = {axis: saved[f"mu_{axis}"] for axis in ("b", "a")}
        for axis, grid in (("b", b), ("a", a)):
            np.testing.assert_array_equal(grid, inputs["axes"][axis])
        if not np.all(np.isfinite(mass)) or mass.min() < -MASS_TOLERANCE:
            raise ValueError(f"Invalid mass for {name}")
        np.testing.assert_allclose(mass.sum(), 1, rtol=0, atol=1e-10)
        np.testing.assert_allclose(
            (a[None, :, None] * mass).sum(), statistics["a"], rtol=1e-12, atol=2e-10,
        )
        edge_details = {}
        for label, asset, dimension, cell, sign, saved_key in EDGES:
            probability = np.take(mass, cell, axis=dimension)
            drift = np.take(drifts[asset], cell, axis=dimension)
            edge_mass = float(probability.sum())
            stationary_mass = float(probability[np.abs(drift) <= DRIFT_TOLERANCE].sum())
            outward = sign * drift
            if not np.isfinite(drift).all() or np.any(outward > 0):
                raise ValueError(f"Outward drift for {name} at {label}")
            np.testing.assert_allclose(edge_mass, statistics[saved_key], rtol=0, atol=4e-14)
            edge_details[label] = {
                "edge_value": float((b if asset == "b" else a)[cell]),
                "mass": edge_mass,
                "at_edge": edge_mass > MASS_TOLERANCE,
                "mass_with_zero_normal_drift": stationary_mass,
                "mass_with_inward_normal_drift": float(probability[outward < -DRIFT_TOLERANCE].sum()),
                "outward_drift_max": float(max(0, outward.max())),
            }
        edge_details["illiquid_upper"]["share_of_illiquid_wealth"] = (
            edge_details["illiquid_upper"]["mass"] * a[-1] / statistics["a"]
        )
        union = np.zeros(mass.shape, dtype=bool)
        union[[0, -1]] = True
        union[:, [0, -1]] = True
        edge_details["any_asset_edge_mass"] = float(mass[union].sum())
        province[name] = edge_details
        rows.append(
            {"province": name, "population_persons": pop[-1],
             **{f"{k}_{metric}": data[metric] for k, data in edge_details.items() if isinstance(data, dict)
                for metric in ("edge_value", "mass", "at_edge", "mass_with_zero_normal_drift",
                               "mass_with_inward_normal_drift", "outward_drift_max")},
             "illiquid_upper_share_of_illiquid_wealth": edge_details["illiquid_upper"]["share_of_illiquid_wealth"],
             "any_asset_edge_mass": edge_details["any_asset_edge_mass"],
             "worksite_wage": statistics["worksite_wage"], "equivalent_wage": statistics["equivalent_wage"]}
        )

    labels = [edge[0] for edge in EDGES]
    combined = {}
    for label in labels:
        min_name = min(province, key=lambda n: province[n][label]["mass"])
        max_name = max(province, key=lambda n: province[n][label]["mass"])
        combined[label] = {
            "provinces_with_mass": sum(province[n][label]["at_edge"] for n in inputs["names"]),
            "grid_edge": province[min_name][label]["edge_value"],
            "min_mass": province[min_name][label]["mass"], "min_mass_province": min_name,
            "max_mass": province[max_name][label]["mass"], "max_mass_province": max_name,
            "population_weighted_mass": float(np.average(
                [province[n][label]["mass"] for n in inputs["names"]], weights=pop)),
            "population_weighted_mass_with_zero_normal_drift": float(np.average(
                [province[n][label]["mass_with_zero_normal_drift"] for n in inputs["names"]], weights=pop)),
            "max_outward_drift": max(province[n][label]["outward_drift_max"] for n in inputs["names"]),
        }
    combined["illiquid_upper"]["max_share_of_illiquid_wealth"] = max(
        province[n]["illiquid_upper"]["share_of_illiquid_wealth"] for n in inputs["names"]
    )
    wage_bounds = {
        "min_worksite_wage": min(row["worksite_wage"] for row in rows),
        "max_worksite_wage": max(row["worksite_wage"] for row in rows),
        "min_equivalent_wage": min(row["equivalent_wage"] for row in rows),
        "max_equivalent_wage": max(row["equivalent_wage"] for row in rows),
        "equity_root_bracket": sorted(inputs["settings"]["rates"]),
        "equity_rate": result["r_a"],
        "liquid_rate": result["r_b"],
    }
    if (min(wage_bounds["min_worksite_wage"], wage_bounds["min_equivalent_wage"]) <= 0
            or not wage_bounds["equity_root_bracket"][0] < result["r_a"] < wage_bounds["equity_root_bracket"][-1]):
        raise ValueError("A wage or the equity root is on an invalid domain boundary")
    report = {
        "provinces": len(rows), "all_provinces_free_of_asset_edges": not any(
            data["provinces_with_mass"] for data in combined.values()),
        "mass_tolerance": MASS_TOLERANCE, "normal_drift_tolerance": DRIFT_TOLERANCE,
        "edge_summary": combined, "price_diagnostics": wage_bounds,
        "population_weighted_mass_at_any_edge": float(np.average(
            [province[name]["any_asset_edge_mass"] for name in inputs["names"]], weights=pop)),
        "province": province, "result_sha256": digest(result_path),
        "verification_sha256": digest(directory / "VERIFICATION.json"),
        "auditor_sha256": digest(Path(__file__)),
        "scientific_acceptance": result["scientific_acceptance"],
        "Results": result["Results"], "REAL_GE": result["REAL_GE"],
    }
    with (directory / "BOUNDARY_BY_PROVINCE.csv").open("x", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with (directory / "BOUNDARY_AUDIT.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps({key: value for key, value in report.items() if key != "province"}, ensure_ascii=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    inspect(cli.parse_args().directory)

