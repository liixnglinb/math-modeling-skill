"""Run rolling-origin seasonal-trend regression against a seasonal baseline."""

import csv
import json
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parent


def design(weeks):
    phase = (weeks - 1) % 4
    return np.column_stack((np.ones(len(weeks)), weeks, phase == 1, phase == 2, phase == 3))


def predict(values, end, window=None):
    first = max(0, end - window) if window else 0
    train = design(np.arange(first + 1, end + 1))
    coefficient, _, rank, _ = np.linalg.lstsq(train, values[first:end], rcond=None)
    if rank != train.shape[1]:
        raise ValueError("Insufficient rank for seasonal-trend regression")
    return design(np.arange(end + 1, end + 5)) @ coefficient


def main():
    with (ROOT / "demand.csv").open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    if [int(row["week"]) for row in rows] != list(range(1, 49)):
        raise ValueError("Expected one ordered observation for every week from 1 to 48")
    demand = np.array([int(row["demand"]) for row in rows])
    errors = {"baseline": [], "full_history": [], "recent_24": []}
    records = []
    for end in (32, 36, 40, 44):
        candidates = {
            "baseline": demand[end - 4:end],
            "full_history": predict(demand, end),
            "recent_24": predict(demand, end, 24),
        }
        for offset in range(4):
            index = end + offset
            record = {"week": index + 1, "observed": int(demand[index]), "origin": end}
            for label, estimates in candidates.items():
                record[label] = float(estimates[offset])
                errors[label].append(abs(record[label] - record["observed"]))
            records.append(record)
    scores = {label: mean(values) for label, values in errors.items()}
    if len(records) != 16 or any(row["week"] <= row["origin"] for row in records):
        raise ValueError("Unexpected validation coverage")
    result = {
        "mae": scores, "predictions": predict(demand, 48).tolist(),
        "improvement_pct": 100 * (scores["baseline"] - scores["full_history"]) / scores["baseline"],
        "worst_backtest_error": max(errors["full_history"]), "backtest": records,
    }
    (ROOT / "results.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    figure, axes = plt.subplots(figsize=(6.6, 2.65), layout="constrained")
    weeks = [row["week"] for row in records]
    axes.plot(weeks, [row["observed"] for row in records], "o-", color="#19252e", label="Observed")
    axes.plot(weeks, [row["full_history"] for row in records], "s--", color="#107e76", label="Seasonal trend")
    axes.plot(weeks, [row["baseline"] for row in records], ":", color="#855237", label="Seasonal baseline")
    axes.set(xlabel="Week", ylabel="Demand (boxes)", xticks=[33, 36, 40, 44, 48])
    axes.legend(ncols=3, loc="upper left", fontsize=8, frameon=False)
    axes.grid(alpha=0.18)
    figure.savefig(ROOT / "backtest.pdf")
    plt.close(figure)
    print(json.dumps({key: value for key, value in result.items() if key != "backtest"}))


if __name__ == "__main__":
    main()
