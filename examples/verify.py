"""Reproduce the two examples and exercise observable failure cases in a temporary project."""

import json
import math
from pathlib import Path
import shutil
from statistics import mean
import subprocess
import sys
from tempfile import TemporaryDirectory


EXAMPLES = Path(__file__).resolve().parent
SCRIPTS = EXAMPLES.parent / "cumcm-paper" / "scripts"


def cli(*args, expected=0, contains=""):
    proc = subprocess.run([sys.executable, "-X", "utf8", *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    output = proc.stdout + proc.stderr
    if (expected == 0 and proc.returncode != 0) or (expected != 0 and proc.returncode == 0):
        raise AssertionError(output)
    assert contains in output, output
    return output


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def reproduce(project, name, input_name):
    folder = project / name
    folder.mkdir()
    for entry in ("problem.md", "solve.py", "paper.md", "claims.json", input_name):
        shutil.copyfile(EXAMPLES / name / entry, folder / entry)
    missing = folder / input_name
    backup = missing.with_suffix(".missing")
    missing.rename(backup)
    cli(folder / "solve.py", expected=1, contains="FileNotFoundError")
    assert not (folder / "results.json").exists()
    backup.rename(missing)
    cli(folder / "solve.py")
    command = (SCRIPTS / "paper.py", folder / "paper.md", folder / "claims.json",
               "--out", folder / "build")
    cli(*command, contains="Bound values:")
    cli(*command, "--check")
    report = load(folder / "build" / "paper-audit.json")
    assert all(report["checks"].values())
    assert report["body_starts"] == 2 < report["appendix_starts"]
    return folder, command


def main():
    with TemporaryDirectory(prefix="cumcm-example-check-") as temp:
        isolated = Path(temp)
        opt, compile_opt = reproduce(isolated, "optimization", "network.json")
        forecast, _ = reproduce(isolated, "forecasting", "demand.csv")
        costs = load(opt / "results.json")
        assert [costs[key]["total_cost"] for key in ("baseline", "optimal", "stress")] == [643, 580, 662]
        assert costs["optimal"]["lp_lower_bound"] == 580
        assert costs["optimal"]["open"] == ["B", "C"]
        assert math.isclose(costs["savings_pct"], 100 * 63 / 643)
        model = load(forecast / "results.json")
        comparison = model["backtest"]
        assert [row["week"] for row in comparison] == list(range(33, 49))
        for label, score in model["mae"].items():
            error = mean(abs(row["observed"] - row[label]) for row in comparison)
            assert math.isclose(error, score)
        assert model["mae"]["full_history"] < model["mae"]["baseline"]
        assert (forecast / "backtest.pdf").is_file()

        costs["optimal"]["total_cost"] += 10
        save(opt / "results.json", costs)
        cli(*compile_opt, "--check", expected=1, contains="Paper changed")
        network = load(opt / "network.json")
        network["demand"] = [200, 200, 200]
        save(opt / "network.json", network)
        cli(opt / "solve.py", contains="infeasible")
        assert load(opt / "results.json")["optimal"] == {"status": "infeasible"}
        cli(*compile_opt, "--check", expected=1)

        paper = isolated / "probe.md"
        corpus = isolated / "source.txt"
        report = isolated / "originality.json"
        copied = "在同一个计算口径下比较两种调度方案所得的差额需要通过独立约束检查确认供货条件及需求清单"
        source = f"摘要\n\n{copied}。\n\n在本文中使用相同字句核对内部重复：{copied}。\n\n# 参考文献\n\n{copied}。"
        paper.write_text(source, encoding="utf-8")
        corpus.write_text(copied, encoding="utf-8")
        cli(SCRIPTS / "originality.py", paper, "--corpus", corpus, "--out", report)
        originality = load(report)
        assert originality["corpus_status"] == "compared"
        assert len(originality["corpus_matches"]) == 2
        assert len(originality["internal_matches"]) == 1
        cli(SCRIPTS / "originality.py", paper, "--out", report)
        assert load(report)["corpus_status"] == "insufficient_text_or_corpus"
        corpus.write_text(
            "分别在第 32、36、40、44 周末做四步预测，每次只使用已观测周。"
            "模型在每个原点重新拟合，基线只复制上一周期。",
            encoding="utf-8",
        )
        cli(SCRIPTS / "originality.py", forecast / "build" / "paper.pdf",
            "--corpus", corpus, "--out", report)
        pdf_overlap = load(report)
        assert pdf_overlap["pdf_pages_without_extractable_text"] == []
        assert any("做四步预测" in hit["shared_normalized_excerpt"]
                   for hit in pdf_overlap["corpus_matches"])
    print("Two papers reproduced; missing materials, infeasibility, changed numbers and overlap verified.")


if __name__ == "__main__":
    main()
