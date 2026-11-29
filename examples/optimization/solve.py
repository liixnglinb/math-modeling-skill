"""Solve the facility-location cases with SciPy, cross-check by enumerating open warehouses."""

from itertools import product
import json
from pathlib import Path

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, linprog, milp


ROOT = Path(__file__).resolve().parent


def solve(data, demand, force_open):
    capacity = np.array(data["capacity"])
    fixed = np.array(data["fixed_cost"])
    unit = np.array(data["unit_cost"])
    m, n = unit.shape
    supply = np.repeat(np.eye(m), n, axis=1)
    delivery = np.tile(np.eye(n), (1, m))
    objective = np.r_[fixed, unit.ravel()]
    bounds = Bounds(np.r_[np.full(m, int(force_open)), np.zeros(m * n)],
                    np.r_[np.ones(m), np.full(m * n, np.inf)])
    constraints = [
        LinearConstraint(np.c_[-np.diag(capacity), supply], -np.inf, 0),
        LinearConstraint(np.c_[np.zeros((n, m)), delivery], demand, demand),
    ]
    fit = milp(objective, integrality=np.ones(m + m * n), bounds=bounds,
               constraints=constraints, options={"mip_rel_gap": 0})
    pairs = [(1,) * m] if force_open else product((0, 1), repeat=m)
    checked = []
    for opened in pairs:
        lp = linprog(unit.ravel(), A_ub=supply, b_ub=capacity * opened,
                     A_eq=delivery, b_eq=demand, method="highs")
        if lp.success:
            checked.append((float(lp.fun + fixed @ np.array(opened)), opened))
        elif lp.status != 2:
            raise RuntimeError(lp.message)
    if fit.status == 2 and not checked:
        return {"status": "infeasible"}
    if not fit.success or not checked:
        raise RuntimeError(f"Could not corroborate solution: {fit.message}")
    rounded = np.rint(fit.x).astype(int)
    if not np.allclose(rounded, fit.x, rtol=0, atol=1e-6):
        raise ValueError("Solver returned non-integer decision values")
    opened = rounded[:m]
    shipment = rounded[m:].reshape(m, n)
    fixed_total = int(fixed @ opened)
    freight = int(np.sum(unit * shipment))
    cost = fixed_total + freight
    if not (np.all(shipment >= 0) and np.all(shipment.sum(axis=1) <= capacity * opened)
            and np.array_equal(shipment.sum(axis=0), demand)
            and np.isclose(cost, min(score for score, _ in checked), rtol=0, atol=1e-7)):
        raise ValueError("Independent feasibility or cost check failed")
    return {
        "status": "optimal", "total_cost": cost, "fixed_cost": fixed_total, "freight": freight,
        "open": [name for name, flag in zip(data["warehouses"], opened) if flag],
        "shipments": shipment.tolist(), "lp_lower_bound": min(score for score, _ in checked),
        "feasible_patterns": len(checked),
    }


def main():
    data = json.loads((ROOT / "network.json").read_text(encoding="utf-8"))
    demand = np.array(data["demand"])
    rate = data["increase_percent"]
    stressed = (demand * (100 + rate) + 99) // 100
    baseline = solve(data, demand, True)
    optimum = solve(data, demand, False)
    result = {"baseline": baseline, "optimal": optimum, "stress": solve(data, stressed, False)}
    if baseline["status"] == optimum["status"] == "optimal":
        result["savings_pct"] = 100 * (baseline["total_cost"] - optimum["total_cost"]) / baseline["total_cost"]
    (ROOT / "results.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
