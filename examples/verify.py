"""Reproduce the two examples and exercise observable failure cases in a temporary project."""

import json
import math
import os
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


def test_layout_audit(isolated):
    """版式探针：符号表一行两符号、5 个 c 列的宽表都要被静态审计抓到；标题自动编号且居中。"""
    folder = isolated / "layout"
    folder.mkdir()
    (folder / "results.json").write_text(json.dumps({"score": 1.234}), encoding="utf-8")
    (folder / "claims.json").write_text(json.dumps({
        "s": {"file": "results.json", "key": "/score", "question": "Q1",
              "evidence": "solve.py", "format": ".2f"}}), encoding="utf-8")
    (folder / "paper.md").write_text(
        "---\ntitle: \"版式探针\"\n---\n\n# 摘要\n\n"
        "**针对问题 1、**用探针检查排版，数值为 {{claim:s}}。\n\n"
        "**关键词：**甲；乙；丙\n\n<!-- cumcm:body -->\n\n# 问题重述\n\n探针正文。\n\n"
        "# 符号说明\n\n| 序号 | 符号 | 含义 | 单位 |\n| --- | --- | --- | --- |\n"
        "| 1 | $\\Omega$, $R_0$ | 两个符号挤一行 | — |\n| 2 | $P$ | 功率 | kW |\n\n"
        "表 1  符号表\n\n| 指标 | 甲 | 乙 | 丙 | 丁 | 戊 |\n| --- | --- | --- | --- | --- | --- |\n"
        "| 数值 | 1 | 2 | 3 | 4 | 5 |\n\n表 2  宽表\n\n<!-- cumcm:appendix -->\n\n# 参考文献\n",
        encoding="utf-8")
    cli(SCRIPTS / "paper.py", folder / "paper.md", folder / "claims.json", "--out", folder / "build")
    audit = load(folder / "build" / "paper-audit.json")
    kinds = {warning["type"] for warning in audit["warnings"]}
    assert "symbol_row_packed" in kinds, kinds
    assert "table_many_c_columns" in kinds, kinds
    assert audit["checks"]["body_starts_with_section"], audit["checks"]
    assert audit["checks"]["continuous_footer_numbers"], audit["checks"]
    tex = (folder / "build" / "paper.tex").read_text(encoding="utf-8")
    assert "\\textbf{关键词：}" in tex and "甲\u3000\u3000乙" in tex, "keywords not normalized"
    assert "\\floatplacement{table}{H}" in tex, "tables must be pinned with [H]"
    assert "\\needspace" not in tex, "pandoc 的 needspace 会把放得下的表顶成空白页"
    assert "\\endfoot" in tex, "跨页表格的中间页没有底线：必须补 \\endfoot"
    import importlib.util
    spec = importlib.util.spec_from_file_location("paper_mod", SCRIPTS / "paper.py")
    paper_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(paper_mod)
    prose = ("\\section{模型评价与改进}\\label{x}\n\\subsection{模型优点}\n"
             "第一，框架统一。第二，求解快。\n\\clearpage\n")
    kinds = {warning["type"] for warning in paper_mod.layout_warnings(prose, "")}
    assert "evaluation_not_itemized" in kinds, kinds
    itemized = prose.replace(
        "第一，框架统一。第二，求解快。\n",
        "".join("（%d）第 %d 条。\n\n" % (n, n) for n in range(1, 7)))
    kinds = {warning["type"] for warning in paper_mod.layout_warnings(itemized, "")}
    assert "evaluation_not_itemized" not in kinds, kinds
    import pymupdf
    with pymupdf.open(folder / "build" / "paper.pdf") as doc:
        words = doc[1].get_text("words")
    head = [word for word in words if abs(word[1] - words[0][1]) < 3]
    left, right = min(word[0] for word in head), max(word[2] for word in head)
    assert abs((left + right) / 2 - 595.28 / 2) < 12, "一级标题必须居中"
    assert "".join(word[4] for word in head).startswith("一、问题重述"), head


def test_quality_gate(isolated):
    """内容门禁四条：空话无数字、连续公式墙、图表缺解读、问题分析带公式。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("gate", SCRIPTS / "quality_gate.py")
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)

    prose = (
        "# 问题分析\n\n本题情况复杂，需要深入分析。\n\n"
        "# 模型建立\n\n"
        "本文方法显著提升了求解效率，效果良好。\n\n"
        "$$x=1$$\n$$y=2$$\n$$z=3$$\n\n"
        "如图 3 所示，效果很好。\n"
    )
    kinds = {item["type"] for item in gate.check(markdown=prose)}
    assert "empty_claim_words" in kinds, kinds
    assert "figure_no_discussion" in kinds, kinds

    formula_only = (
        "# 问题分析\n\n这一章本该只讲思路，却直接摆了三个公式：\n\n"
        "\\begin{equation}a=1\\end{equation}\n"
        "\\begin{equation}b=2\\end{equation}\n"
        "\\begin{equation}c=3\\end{equation}\n"
    )
    kinds = {item["type"] for item in gate.check(markdown=formula_only)}
    assert "formula_wall" in kinds, kinds
    assert "analysis_has_formula" in kinds, kinds

    clean = (
        "# 问题分析\n\n总领主线一句话，逐问拆解四要素。\n\n# 模型建立\n\n"
        "由功率平衡可得：\n\n\\begin{equation}a=1\\end{equation}\n\n"
        "其中 $a$ 为购电功率（kW），当容量取尽时约束自动变为等式。再看下一层：\n\n"
        "\\begin{equation}b=2\\end{equation}\n\n"
        "这里 $b$ 为放电功率（kW），与 $a$ 通过效率耦合，效率取 0.9。\n\n"
        "如图 3 所示，" + "储能先充后放，费用下降来自峰谷价差，"
        "该阈值规则可直接交给下一问做初始解。" * 4 + "\n"
    )
    kinds = {item["type"] for item in gate.check(markdown=clean)}
    assert not kinds, kinds

    source = isolated / "paper_gate.md"
    source.write_text(prose, encoding="utf-8")
    report = isolated / "quality-gate.json"
    cli(SCRIPTS / "quality_gate.py", source, "--json", report)
    payload = load(report)
    assert payload["count"] >= 2, payload


def test_abstract_overflow(isolated):
    """摘要写超了必须被拦住，不能悄悄把关键词挤到第 2 页。"""
    folder = isolated / "overflow"
    shutil.copytree(EXAMPLES / "optimization", folder, ignore=shutil.ignore_patterns("build", "*.pdf"))
    paper = folder / "paper.md"
    text = paper.read_text(encoding="utf-8")
    filler = "本研究进一步说明了该结论在更多场景下的适用性，并补充了必要的讨论与对比。" * 70
    assert "\n<!-- cumcm:body -->" in text
    text = text.replace("\n<!-- cumcm:body -->", "\n\n" + filler + "\n\n<!-- cumcm:body -->", 1)
    paper.write_text(text, encoding="utf-8")
    output = cli(SCRIPTS / "paper.py", paper, folder / "claims.json",
                 "--out", folder / "build", expected=1, contains="Review required")
    assert "abstract_one_page" in output or "abstract_keywords_on_page_one" in output, output


def test_engine_fallback(isolated):
    """无 ctex 时自动切到 lualatex + layout_lualatex.tex，仍要编译并跑完所有检查。"""
    if not shutil.which("lualatex"):
        print("skip engine fallback: lualatex not installed")
        return
    folder = isolated / "fallback"
    shutil.copytree(EXAMPLES / "optimization", folder, ignore=shutil.ignore_patterns("build", "*.pdf"))
    env = dict(os.environ, CUMCM_FORCE_NO_CTEX="1")
    proc = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPTS / "paper.py"),
                           str(folder / "paper.md"), str(folder / "claims.json"),
                           "--out", str(folder / "build"), "--engine", "lualatex"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    report = load(folder / "build" / "paper-audit.json")
    assert report["engine"] == "lualatex", report.get("engine")
    assert report["pdf_backend"] in {"pymupdf", "poppler"}, report.get("pdf_backend")
    assert all(report["checks"].values()), report["checks"]


def test_package_whitelist(isolated, project):
    """放行官方 AI 披露文件，仍然拦住文件名/注释里的 AI 字眼。"""
    (project / "AI工具使用详情.pdf").write_bytes(b"%PDF-1.4\n% disclosure\n%%EOF\n")
    (project / "solver_gpt.py").write_text("# generated with gpt\nprint(1)\n", encoding="utf-8")
    desktop = isolated / "desktop"
    cli(SCRIPTS / "package.py", project, "--desktop", desktop)
    report = json.loads((desktop / "建模过程存档" / "提交自检报告.json").read_text(encoding="utf-8"))
    where = [item.get("where", "") for item in report["findings"]]
    assert any("solver_gpt.py" in item for item in where), where
    assert not any("AI工具使用详情.pdf" in item for item in where), where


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

        test_abstract_overflow(isolated)
        test_layout_audit(isolated)
        test_quality_gate(isolated)
        test_engine_fallback(isolated)
        test_package_whitelist(isolated, opt)
    print("Two papers reproduced; missing materials, infeasibility, changed numbers and overlap verified.")
    print("Abstract overflow, layout audit, quality gate, engine fallback and AI-disclosure whitelist verified.")


if __name__ == "__main__":
    main()
