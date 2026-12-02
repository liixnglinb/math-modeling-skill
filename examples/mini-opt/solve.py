"""mini-opt 最小算例：三仓三点的容量约束整数配送。

不依赖第三方库（纯枚举），目的是让 verify_smoke.py 在任何机器上都能跑通完整链路：
基线（全开仓最低单价）、主模型（启仓 + 整数配送）、消融（强制单点单仓）、失效边界
（需求上调到容量不可行）。所有数值写入 results.json，由 claims.json 绑定到论文。
"""

import json
from math import ceil
from pathlib import Path

WAREHOUSES = ("A", "B", "C")
POINTS = ("X", "Y", "Z")
CAPACITY = {"A": 80, "B": 70, "C": 65}
FIXED = {"A": 170, "B": 140, "C": 115}
DEMAND = {"X": 34, "Y": 39, "Z": 36}
# 单位运费（元/箱），行=仓、列=需求点
FREIGHT = {
    "A": {"X": 1, "Y": 6, "Z": 8},
    "B": {"X": 5, "Y": 2, "Z": 5},
    "C": {"X": 7, "Y": 4, "Z": 3},
}


def splits(total, caps):
    """把 total 拆给若干仓的所有整数方案，满足每仓上限。"""
    if not caps:
        if total == 0:
            yield ()
        return
    head, rest = caps[0], caps[1:]
    for amount in range(0, min(total, head) + 1):
        for tail in splits(total - amount, rest):
            yield (amount,) + tail


def solve(open_set, demand, single_source=False):
    """给定开仓集合与需求，精确求最小运输费（逐点 DP，状态=各仓已用容量）。"""
    active = [name for name in WAREHOUSES if name in open_set]
    if not active:
        return None
    index = {name: position for position, name in enumerate(active)}
    # 状态：各仓已用容量元组 → (累计运费, 逐点分仓方案)
    states = {tuple(0 for _ in active): (0, {})}
    for point in POINTS:
        options = []
        if single_source:
            options = [{name: demand[point]} for name in active
                       if demand[point] <= CAPACITY[name]]
        else:
            for combo in splits(demand[point], [CAPACITY[name] for name in active]):
                options.append({name: amount for name, amount in zip(active, combo) if amount})
        if not options:
            return None
        nxt = {}
        for used, (cost, plan) in states.items():
            for pick in options:
                load = list(used)
                ok = True
                for name, amount in pick.items():
                    load[index[name]] += amount
                    if load[index[name]] > CAPACITY[name]:
                        ok = False
                        break
                if not ok:
                    continue
                key = tuple(load)
                freight = cost + sum(amount * FREIGHT[name][point]
                                     for name, amount in pick.items())
                if key not in nxt or freight < nxt[key][0]:
                    nxt[key] = (freight, {**plan, point: pick})
        states = nxt
        if not states:
            return None
    freight, plan = min(states.values(), key=lambda item: item[0])
    return {"total_cost": freight + sum(FIXED[name] for name in active), "freight": freight,
            "fixed_cost": sum(FIXED[name] for name in active),
            "open": list(active), "plan": plan}


def main():
    baseline = solve(set(WAREHOUSES), DEMAND)
    candidates = [solve({name for position, name in enumerate(WAREHOUSES) if mask >> position & 1},
                        DEMAND)
                  for mask in range(1, 1 << len(WAREHOUSES))]
    optimal = min((item for item in candidates if item), key=lambda item: item["total_cost"])
    savings = (baseline["total_cost"] - optimal["total_cost"]) / baseline["total_cost"] * 100
    single = solve(set(optimal["open"]), DEMAND, single_source=True)
    degradation = (single["total_cost"] - optimal["total_cost"]) / optimal["total_cost"] * 100

    # 失效边界：需求等比上调，直到所选仓组合容量不足，记录最后一个可行倍率。
    factor, last_feasible = 1.0, 1.0
    while factor <= 2.0:
        scaled = {point: ceil(DEMAND[point] * factor) for point in POINTS}
        if solve(set(optimal["open"]), scaled) is None:
            break
        last_feasible, factor = factor, round(factor + 0.05, 2)
    scaled_fail = {point: ceil(DEMAND[point] * factor) for point in POINTS}

    results = {
        "baseline": {"total_cost": baseline["total_cost"],
                     "freight": baseline["freight"], "fixed_cost": baseline["fixed_cost"]},
        "optimal": {"total_cost": optimal["total_cost"],
                    "freight": optimal["freight"], "fixed_cost": optimal["fixed_cost"],
                    "open": optimal["open"]},
        "savings_pct": round(savings, 2),
        "ablation": {"total_cost": single["total_cost"], "degradation_pct": round(degradation, 2),
                     "rule": "每个需求点只允许单仓供货"},
        "failure": {"last_feasible_factor": last_feasible,
                    "fail_factor": factor,
                    "fail_capacity": sum(CAPACITY[name] for name in optimal["open"]),
                    "fail_demand": sum(scaled_fail.values())},
    }
    Path("results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
