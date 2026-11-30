"""Exercise confirmed, stale, and partial delivery paths with an actual solver run."""

import re
import shutil
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf

sys.dont_write_bytecode = True
from verify import EXAMPLES, SCRIPTS, cli, load, save


def verify(root):
    def workflow(*args, **kwargs):
        return cli(SCRIPTS / "workflow.py", "--root", root, *args, **kwargs)

    def text(name, value):
        (root / name).write_text(value, encoding="utf-8")

    def status():
        return load(root / "workflow-state.json")["stages"]

    def render_and_scan():
        cli(SCRIPTS / "paper.py", root / "paper.md", root / "claims.json", "--out", root / "build")
        cli(SCRIPTS / "originality.py", root / "build" / "paper.md", "--out", root / "originality.json")

    def review(verdict, comment, checksum=None):
        if checksum is None:
            checksum = sha256((root / "audit.json").read_bytes()).hexdigest()
        text("review.md", f"review_status: {verdict}\nreviewer: 模拟独立审稿人\n"
                          f"audit_sha256: {checksum}\n\n{comment}")
        text("rebuttal.md", "# Rebuttal\n\n本轮无分级意见，无需关闭项。\n")

    case = EXAMPLES / "optimization"
    for name in ("network.json", "solve.py", "paper.md", "claims.json"):
        shutil.copyfile(case / name, root / name)
    schematic = root / "schematic.pdf"
    with pymupdf.open() as doc:
        doc.new_page(width=280, height=48).insert_text((15, 24), "Example warehouse network")
        doc.save(schematic)
    source = (root / "paper.md").read_text(encoding="utf-8")
    text("paper.md", source.replace("# 模型、假设与求解",
                                    "![仓网示意](schematic.pdf)\n\n# 模型、假设与求解"))
    text("problem.md", "# 模拟题\n\n## Q1 全开仓\n最低成本。\n\n"
                       "## Q2 自由选择\n最低成本。\n\n## Q3 需求增加\n重做方案。")
    text("data.md", "network.json 是模拟附件。需求单位为箱，费用单位为元。")
    text("routes.md", "比较直接整数规划和固定开仓模式枚举。选整数规划主解，枚举核对。")
    text("assumptions.md", "需求确定、整箱发送，在配货约束中生效。")
    text("symbols.md", "y 启用变量，x 调拨箱数，与 solve.py 的决策向量对应。")
    text("model.md", "以最低总费用为目标，满足启用、容量、供应平衡和整数性。")
    text("execution.md", "运行入口 python solve.py；运行 ID 为 solve-01；SciPy HiGHS。")
    text("validation.md", "从调拨矩阵逐项复算。穷举不同开仓组合的松弛下界。")
    text("delivery.md", "模拟样稿。复跑 solve.py。语料和 AIGC 模型未接入该测试。")
    text("claim-evidence.md", """# 核心主张—证据映射表

| 核心主张 | 支撑证据 | 对比基线 | 潜在质疑 | 回应与边界 |
| --- | --- | --- | --- | --- |
| 全开仓成本可复算 | {{claim:baseline}} 与 solve.py | 手工全开仓方案 | 单位是否统一 | 第 1 问按箱和元复核，限本题数据 |
| 自主选仓降低费用 | {{claim:optimal}}、{{claim:savings}} 与图 1 | 全开仓基线 | 是否满足容量 | 第 2 问逐项复核约束 |
| 需求上升后方案仍可行 | {{claim:stress}} 与压力重跑 | 原需求方案 | 是否可外推 | 仅对题给压力情景成立 |
""")
    text("rebuttal.md", "# Rebuttal\n\n本轮无分级意见，无需关闭项。\n")

    workflow("init", "--mode", "training")
    workflow("complete", 1)
    workflow("complete", 2, "--watch", "network.json")
    workflow("complete", 3, expected=1, contains="human confirmation")
    workflow("confirm", "route", "--record", "模拟测试中已确认路线。")
    workflow("confirm", "assumptions", "--record", "模拟测试中已确认模型假设。")
    workflow("complete", 3)
    workflow("run", "--id", "solve-01", "--input", "solve.py", "--input", "network.json",
             "--output", "results.json", "--", sys.executable, "solve.py")
    workflow("run", "--id", "stale-probe", "--input", "solve.py", "--output", "results.json",
             "--", sys.executable, "-c", "from pathlib import Path; Path('results.json').touch()",
             expected=1, contains="did not verify")
    failed = load(root / "logs" / "stale-probe.json")
    assert failed["missing_outputs"] == ["results.json"]
    assert (root / failed["failed_outputs"]["results.json"]).stat().st_size == 0
    result = load(root / "results.json")
    assert result["optimal"]["total_cost"] == 580
    workflow("complete", 4, "--run", "solve-01")
    workflow("complete", 5)

    rows = []
    for qid, section, answer, claims in (
        ("Q1", "问题一　全开仓基准", "全开仓的最小总费用见实际结果。", ["baseline"]),
        ("Q2", "问题二　自主选仓", "启用 B、C，节省率见结果与核算。", ["optimal", "savings"]),
        ("Q3", "问题三　需求上升", "增加需求后复算启用仓与总费用。", ["stress"]),
    ):
        rows.append({"id": qid, "section": section, "status": "verified", "answer": answer,
                     "method": "code", "model": "model.md", "validation": "validation.md",
                     "evidence": ["results.json"], "code": ["solve.py"], "runs": ["solve-01"],
                     "claims": claims, "abstract_claims": claims})
    coverage = root / "coverage.json"
    save(coverage, {"questions": rows[:2]})
    workflow("coverage", expected=1, contains="Coverage missing questions: Q3")
    save(coverage, {"questions": rows})
    workflow("complete", 6)
    assert "Q3 · 已验证" in (root / "coverage.md").read_text(encoding="utf-8")

    paper = (root / "paper.md").read_text(encoding="utf-8")
    # Remove a repeated body claim, leave the abstract claim and its valid result.
    body_start = paper.index("<!-- cumcm:body -->")
    broken = paper[:body_start] + paper[body_start:].replace("{{claim:baseline}}", "643")
    text("paper.md", broken)
    workflow("audit", expected=1, contains="Abstract claims absent from body")
    text("paper.md", paper)
    blueprint = root / "claim-evidence.md"
    blueprint.rename(root / "claim-evidence.missing")
    workflow("complete", 7, expected=1, contains="claim-evidence.md")
    (root / "claim-evidence.missing").rename(blueprint)
    workflow("complete", 7)
    workflow("audit", contains="Consistency audit: pass")
    review("changes_required", "待复核。")
    workflow("complete", 8, expected=1, contains="independent review")
    review("pass", "各问结果已核算。", checksum="0" * 64)
    workflow("complete", 8, expected=1, contains="different audit revision")
    review("pass", "各问结果已核算，但曾有一项模型硬伤。[CRITICAL-1] 容量约束漏写；"
                  "[MAJOR-1] 消融证据需要补充定位。")
    workflow("complete", 8, expected=1, contains="Unclosed review findings")
    workflow("complete", 9, expected=1, contains="Stage 8 must be current")
    row = ("| [CRITICAL-1] | CRITICAL | 已采纳 | solve.py 与论文第 2 问补容量约束 | "
           "重跑全部算例后复核通过 |\n"
           "| [MAJOR-1] | MAJOR | 说明理由 | validation.md 已列出去模块实验，review 原定位有误 | "
           "独立核查后原结论不变，无需再改正文 |\n")
    table = ("# Rebuttal\n\n| 意见编号 | 严重级别 | 处理结论 | 具体改动文件与位置 | 复验结果 |\n"
             "| --- | --- | --- | --- | --- |\n" + row)
    text("rebuttal.md", table)
    workflow("complete", 8, expected=1, contains="Secondary isolated review required")
    # 脚本冒充隔离子 Agent：second_reviewer 写脚本路径直接拦截。
    text("rebuttal.md", table.replace(
        "# Rebuttal\n\n", "# Rebuttal\n\nsecond_review_status: pass\n"
        "second_reviewer: src/recheck.py\nsecond_review_scope: CRITICAL-1\n\n"))
    workflow("complete", 8, expected=1, contains="不能是脚本或文件路径")
    # 注明隔离但缺 PDF 视觉抽检：同样拦截。
    text("rebuttal.md", table.replace(
        "# Rebuttal\n\n", "# Rebuttal\n\nsecond_review_status: pass\n"
        "second_reviewer: 全新上下文隔离复核子 Agent\nsecond_review_scope: CRITICAL-1\n\n"))
    workflow("complete", 8, expected=1, contains="PDF 视觉抽检")
    text("rebuttal.md", table.replace(
        "# Rebuttal\n\n", "# Rebuttal\n\nsecond_review_status: pass\n"
        "second_reviewer: 全新上下文隔离复核子 Agent（含 PDF 视觉抽检）\n"
        "second_review_scope: CRITICAL-1\n\n"))
    workflow("complete", 8)
    workflow("confirm", "results", "--record", "模拟测试中已确认最终结果。")
    render_and_scan()
    report = root / "originality.json"
    good = load(report)
    save(report, {**good, "paper_sha256": "0" * 64})
    workflow("complete", 9, expected=1, contains="different paper revision")
    save(report, good)
    workflow("complete", 9)
    assert status()["9"]["status"] == "complete"
    assert "schematic.pdf" in load(root / "build" / "paper-audit.json")["dependencies"]

    old_figure = schematic.read_bytes()
    schematic.write_bytes(old_figure + b"\n% modified figure version\n")
    assert '"8": "stale"' in workflow("status")
    cli(SCRIPTS / "paper.py", root / "paper.md", root / "claims.json", "--out", root / "build",
        "--check", expected=1, contains="schematic.pdf")
    schematic.write_bytes(old_figure)

    data = root / "results.json"
    before = data.read_bytes()
    result["optimal"]["total_cost"] += 1
    save(data, result)
    assert '"4": "stale"' in workflow("status")
    workflow("audit", expected=1, contains="Run evidence changed")
    data.write_bytes(before)

    assumptions = (root / "assumptions.md").read_bytes()
    text("assumptions.md", "修改上游模型假设，尚未复跑。")
    workflow("confirm", "assumptions", "--record", "模拟测试确认修改后的假设。")
    workflow("complete", 3)
    assert '"4": "stale"' in workflow("status")
    assert '"9": "stale"' in workflow("status")
    assert '"results": false' in workflow("status")
    (root / "assumptions.md").write_bytes(assumptions)
    workflow("confirm", "assumptions", "--record", "模拟测试恢复并确认原假设。")
    workflow("complete", 3)

    workflow("rollback", 5, "--reason", "Q3 尚未核验，保留 Q1 和 Q2 的结果。")
    assert '"5": "stale"' in workflow("status")
    assert '"results": false' in workflow("status")
    assert (root / "build" / "paper.pdf").is_file()
    workflow("complete", 5, "--partial", "--note", "Q3 情景核验未完成。")
    rows[2] = {"id": "Q3", "section": "问题三　需求上升", "status": "unanswered",
               "limitation": "情景核验待补。", "claims": [], "abstract_claims": []}
    save(coverage, {"questions": rows})
    text("paper.md", re.sub(r"问题三将三处需求[^。]+。", "问题三的情景核验尚待完成。", paper, count=1))
    partial_paper = (root / "paper.md").read_text(encoding="utf-8")
    partial_paper = re.sub(r"(## 问题三　需求上升\n\n).*?(?=\n# 局限与使用)",
                           r"\1情景核验尚未完成，结果待验证。\n", partial_paper, flags=re.S)
    text("paper.md", partial_paper)
    workflow("complete", 6)
    workflow("complete", 7)
    workflow("audit", contains="Consistency audit: partial")
    assert load(root / "audit.json")["limited_questions"] == ["Q3"]
    review("partial", "确认 Q1/Q2，Q3 待核验。")
    workflow("complete", 8)
    workflow("confirm", "results", "--record", "模拟测试确认前两问与保留的限制。")
    render_and_scan()
    workflow("complete", 9)
    assert status()["9"]["status"] == "partial"


def verify_express(root):
    """express 快跑：4 组核心产物走通九阶段，三维验证缺项仍被拦截。"""
    def workflow(*args, **kwargs):
        return cli(SCRIPTS / "workflow.py", "--root", root, *args, **kwargs)

    def text(name, value):
        (root / name).write_text(value, encoding="utf-8")

    case = EXAMPLES / "optimization"
    for name in ("network.json", "solve.py", "paper.md", "claims.json"):
        shutil.copyfile(case / name, root / name)
    plan = ("# 建模计划\n\n## Q1 全开仓\n最低成本。\n\n## Q2 自由选择\n最低成本。\n\n"
            "## Q3 需求增加\n重做方案。\n\n## 数据体检\n需求单位为箱，费用单位为元。\n\n"
            "## 路线\n整数规划主解，开仓组合枚举核对。\n\n"
            "## 假设与符号\n需求确定、整箱发送；y 启用变量，x 调拨箱数。\n\n"
            "## 求解记录\n运行入口 python solve.py，SciPy HiGHS。\n\n"
            "## 验证\n基线：全开仓方案逐项复算。消融：去掉自主选仓模块后费用退化。"
            "失效：需求超出总容量时模型不可行，已构造反例确认。\n")
    text("model_plan.md", plan.replace("消融：去掉自主选仓模块后费用退化。", ""))
    workflow("init", "--mode", "training", "--pace", "express")
    workflow("complete", 1)
    workflow("complete", 2)
    workflow("complete", 3)
    workflow("run", "--id", "solve-01", "--input", "solve.py", "--input", "network.json",
             "--output", "results.json", "--", sys.executable, "solve.py")
    workflow("complete", 4, "--run", "solve-01")
    workflow("complete", 5, expected=1, contains="消融")
    text("model_plan.md", plan)
    for stage in (1, 2, 3):
        workflow("complete", stage)
    workflow("complete", 4, "--run", "solve-01")
    workflow("complete", 5)

    rows = []
    for qid, section, answer, claims in (
        ("Q1", "问题一　全开仓基准", "全开仓的最小总费用见实际结果。", ["baseline"]),
        ("Q2", "问题二　自主选仓", "启用 B、C，节省率见结果与核算。", ["optimal", "savings"]),
        ("Q3", "问题三　需求上升", "增加需求后复算启用仓与总费用。", ["stress"]),
    ):
        rows.append({"id": qid, "section": section, "status": "verified", "answer": answer,
                     "method": "code", "model": "model_plan.md", "validation": "model_plan.md",
                     "evidence": ["results.json"], "code": ["solve.py"], "runs": ["solve-01"],
                     "claims": claims, "abstract_claims": claims})
    save(root / "coverage.json", {"questions": rows})
    workflow("complete", 6)
    text("claim-evidence.md", """# 核心主张—证据映射表

| 核心主张 | 支撑证据 | 对比基线 | 潜在质疑 | 回应与边界 |
| --- | --- | --- | --- | --- |
| 全开仓成本可复算 | {{claim:baseline}} 与 solve.py | 手工全开仓方案 | 单位是否统一 | 第 1 问按箱和元复核 |
| 自主选仓降低费用 | {{claim:optimal}}、{{claim:savings}} | 全开仓基线 | 是否满足容量 | 第 2 问逐项复核约束 |
| 需求上升后方案仍可行 | {{claim:stress}} 与压力重跑 | 原需求方案 | 是否可外推 | 仅对题给压力情景成立 |
""")
    workflow("complete", 7)
    workflow("audit", contains="Consistency audit: pass")
    checksum = sha256((root / "audit.json").read_bytes()).hexdigest()
    text("review.md", f"review_status: pass\nreviewer: 模拟独立审稿人\n"
                      f"audit_sha256: {checksum}\n\n各问结果已核算。")
    text("rebuttal.md", "# Rebuttal\n\n本轮无分级意见，无需关闭项。\n")
    workflow("complete", 8)
    cli(SCRIPTS / "paper.py", root / "paper.md", root / "claims.json", "--out", root / "build")
    cli(SCRIPTS / "originality.py", root / "build" / "paper.md", "--out", root / "originality.json")
    text("delivery.md", "模拟样稿。复跑 solve.py。语料和 AIGC 模型未接入该测试。")
    workflow("complete", 9)
    state = load(root / "workflow-state.json")
    assert state["pace"] == "express"
    assert state["stages"]["9"]["status"] == "complete"
    assert "model_plan.md" in state["stages"]["5"]["files"]
    for legacy in ("problem.md", "routes.md", "execution.md", "validation.md", "brief.md"):
        assert not (root / legacy).exists(), legacy


if __name__ == "__main__":
    with TemporaryDirectory(prefix="cumcm-workflow-check-") as folder:
        verify(Path(folder))
    with TemporaryDirectory(prefix="cumcm-express-check-") as folder:
        verify_express(Path(folder))
    print("Nine-stage delivery, claim-evidence gate, Rebuttal/second-review closure, "
          "stale evidence, rollback, and partial delivery verified.")
    print("Express four-artifact workflow and mandatory ablation gate verified.")
