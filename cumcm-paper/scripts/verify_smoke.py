"""一键冒烟：把 examples/mini-opt 复制到临时目录，跑完整条链路并打印 PASS/SKIP/FAIL。

链路顺序：
  env_check.py → workflow.py（express：init/complete 1-8）→ quality_gate.py
  → consistency_check.py → paper.py（无 LaTeX 记 SKIP）→ workflow complete 9
  → package.py → verify_submission.py

用法：
  python scripts/verify_smoke.py            # 跑一遍，结束后清理临时目录
  python scripts/verify_smoke.py --keep     # 保留临时目录便于排查
  python scripts/verify_smoke.py --verbose  # 每一步打印完整 stdout

退出码：全部 PASS/SKIP 为 0；任一 FAIL 为 1。
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent.parent  # 仓库根（含 examples/）
SKILL = ROOT / "cumcm-paper"
FIXTURE = ROOT / "examples" / "mini-opt"
SCRIPTS = SKILL / "scripts"

RESULTS = []


def record(status, name, detail=""):
    RESULTS.append((status, name, detail))
    print(f"[{status}] {name}" + (f"  —— {detail}" if detail else ""))


def run(command, cwd, timeout=600):
    return subprocess.run([sys.executable, "-X", "utf8", *map(str, command)], cwd=str(cwd),
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout)


def tail(text, lines=3):
    rows = [row.strip() for row in (text or "").splitlines() if row.strip()]
    return " | ".join(rows[-lines:])[:300]


def env_state(project):
    """读 env_check 的结构化结果，供后续步骤决定 SKIP 还是 PASS。"""
    result = run([SCRIPTS / "env_check.py", "--json"], ROOT)
    if result.returncode != 0:
        record("FAIL", "env_check.py", tail(result.stderr or result.stdout))
        return {}
    try:
        state = json.loads(result.stdout)
    except json.JSONDecodeError:
        record("FAIL", "env_check.py", "无法解析 --json 输出")
        return {}
    return state


def step_workflow(project, state):
    wf = [SCRIPTS / "workflow.py", "--root", project]
    sequence = [
        ("workflow init（express）", ["init", "--mode", "training", "--pace", "express"]),
        ("complete 1 审题", ["complete", "1"]),
        ("complete 2 数据", ["complete", "2"]),
        # 故意先走 --skip-pre-review，验证"前置快审不阻塞"这条非阻塞退路。
        ("complete 3 路线（跳过前置快审）", ["complete", "3", "--skip-pre-review"]),
    ]
    for name, args in sequence:
        result = run(wf + args, ROOT)
        if result.returncode != 0:
            record("FAIL", name, tail(result.stdout + result.stderr))
            return False
        record("PASS", name, tail(result.stdout, 1))

    # 写一份 pass 版前置快审，确认 status 能读出结论（读取失败也只降级为 WARN）。
    (project / "pre_review.md").write_text(
        "pre_review_status: pass\n"
        "pre_reviewer: verify_smoke 夹具（非隔离，仅演示格式）\n"
        "scope: 阶段 3 路线与模型\n"
        "结论：小问清单、约束、痛点升维与试算均成立。\n", encoding="utf-8")
    status = run(wf + ["status"], ROOT)
    if status.returncode == 0 and '"pre_review": "pass"' in status.stdout.replace(" ", " "):
        record("PASS", "pre_review 状态可读", "status 输出 pre_review=pass")
    else:
        record("SKIP", "pre_review 状态可读", "status 未显示 pass（不影响其它步骤）")

    result = run(wf + ["run", "--id", "solve-01", "--input", "solve.py",
                       "--output", "results.json", "--", sys.executable, "solve.py"], ROOT)
    if result.returncode != 0:
        record("FAIL", "workflow run（solve.py）", tail(result.stdout + result.stderr))
        return False
    record("PASS", "workflow run（solve.py）", "results.json 已登记")

    for name, args in [
        ("complete 4 求解", ["complete", "4", "--run", "solve-01"]),
        ("complete 5 三维验证", ["complete", "5"]),
        ("complete 6 逐问闭环", ["complete", "6"]),
        ("complete 7 论证蓝图与绑定", ["complete", "7"]),
        ("audit 自动审计", ["audit"]),
    ]:
        result = run(wf + args, ROOT)
        if result.returncode != 0:
            record("FAIL", name, tail(result.stdout + result.stderr))
            return False
        record("PASS", name, tail(result.stdout, 1))

    # 终稿审稿三段头必须与当前 audit 对齐，reviewer 用夹具身份、审稿意见为空表。
    digest = __import__("hashlib").sha256(
        (project / "audit.json").read_bytes()).hexdigest()
    (project / "review.md").write_text(
        f"review_status: pass\nreviewer: verify_smoke 夹具（无实质审稿意见，仅验证链路）\n"
        f"audit_sha256: {digest}\n\n## 审稿结论\n\n夹具审稿：只验证三行头、编号对应与 Rebuttal 闭环能跑通，"
        "不构成对内容的实质审查。\n", encoding="utf-8")
    (project / "rebuttal.md").write_text(
        "| 意见编号 | 严重级别 | 处理结论 | 改动位置 | 复验结果 |\n"
        "|---|---|---|---|---|\n", encoding="utf-8")
    result = run(wf + ["complete", "8"], ROOT)
    if result.returncode != 0:
        record("FAIL", "complete 8 终稿审稿", tail(result.stdout + result.stderr))
        return False
    record("PASS", "complete 8 终稿审稿", f"audit_sha256={digest[:12]}…")
    return True


def step_quality(project):
    result = run([SCRIPTS / "quality_gate.py", project / "paper.md"], ROOT)
    if result.returncode != 0:
        record("FAIL", "quality_gate.py", tail(result.stdout + result.stderr))
        return False
    findings = [row for row in result.stdout.splitlines() if row.strip().startswith("[")]
    record("PASS", "quality_gate.py 9 条内容门禁", f"findings={len(findings)}")
    return True


def step_consistency(project):
    result = run([SCRIPTS / "consistency_check.py", project / "paper.md",
                  "--json", project / "consistency.json"], ROOT)
    if result.returncode != 0:
        record("FAIL", "consistency_check.py", tail(result.stdout + result.stderr))
        return False
    record("PASS", "consistency_check.py", tail(result.stdout, 1))
    return True


def step_paper(project, state):
    checks = {item["name"]: item["ok"] for item in state.get("checks", [])} if state else {}
    has_pandoc = checks.get("pandoc", bool(shutil.which("pandoc")))
    has_engine = checks.get("latex-engine", bool(shutil.which("xelatex") or shutil.which("lualatex")))
    has_pdf = checks.get("pdf-check", bool(shutil.which("pdfinfo")))
    if not (has_pandoc and has_engine and has_pdf):
        record("SKIP", "paper.py 编译", "本机缺 pandoc/LaTeX/PDF 校验后端，跳过编译与打包")
        return False
    result = run([SCRIPTS / "paper.py", project / "paper.md", project / "claims.json",
                  "--out", project / "build"], ROOT, timeout=900)
    if result.returncode != 0:
        record("FAIL", "paper.py 编译", tail(result.stdout + result.stderr))
        return False
    record("PASS", "paper.py 编译", tail(result.stdout, 2))
    return True


def step_delivery(project):
    result = run([SCRIPTS / "originality.py", project / "build" / "paper.md",
                  "--out", project / "originality.json"], ROOT)
    if result.returncode != 0:
        record("FAIL", "originality.py（本地无意重复）", tail(result.stdout + result.stderr))
        return False
    record("PASS", "originality.py（本地无意重复）", tail(result.stdout, 1))
    (project / "delivery.md").write_text(
        "# 交付说明（冒烟夹具）\n\n- 复跑入口：`python solve.py`；重编译：`paper.py paper.md claims.json --out build`。\n"
        "- 验证范围：基线/消融/失效三维验证，数值全部绑定 `results.json`。\n"
        "- 保留限制：夹具只验证链路，不作为建模难度或写作范本。\n", encoding="utf-8")
    result = run([SCRIPTS / "workflow.py", "--root", project, "complete", "9"], ROOT, timeout=900)
    if result.returncode != 0:
        record("FAIL", "complete 9 交付", tail(result.stdout + result.stderr))
        return False
    record("PASS", "complete 9 交付", tail(result.stdout, 1))
    return True


def step_package(project, keep):
    desktop = Path(tempfile.mkdtemp(prefix="cumcm-smoke-desktop-"))
    result = run([SCRIPTS / "package.py", project, "--desktop", desktop], ROOT)
    folder = desktop / "参赛作品"
    ok = result.returncode == 0 and (folder / "参赛论文.pdf").is_file()
    if ok:
        record("PASS", "package.py 打包", str(desktop))
        bundle = desktop / "参赛作品.zip"
        with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as archive:
            for item in folder.iterdir():
                archive.write(item, item.relative_to(desktop).as_posix())
        result = run([SCRIPTS / "verify_submission.py", bundle, "--compare-with", folder], ROOT)
        ok = result.returncode == 0
        record("PASS" if ok else "FAIL", "verify_submission.py 实际交付包",
               bundle.name if ok else tail(result.stdout + result.stderr))
    else:
        record("FAIL", "package.py 打包", tail(result.stdout + result.stderr))
    if not keep:
        shutil.rmtree(desktop, ignore_errors=True)
    return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="保留临时项目与打包目录")
    parser.add_argument("--verbose", action="store_true", help="打印每一步完整输出")
    args = parser.parse_args()

    if not FIXTURE.is_dir():
        record("FAIL", "夹具存在", f"缺少 {FIXTURE}")
        return 1
    workdir = Path(tempfile.mkdtemp(prefix="cumcm-smoke-"))
    project = workdir / "mini-opt"
    shutil.copytree(FIXTURE, project, ignore=shutil.ignore_patterns("build", "__pycache__"))
    print(f"临时项目：{project}\n")

    state = env_state(project)
    ready = state.get("ready")
    if ready is True:
        record("PASS", "env_check.py", "ready=true")
    elif ready is False:
        record("SKIP", "env_check.py", "ready=false（缺依赖时后续编译步骤自动 SKIP）")
    workflow_ok = step_workflow(project, state)
    step_quality(project)
    step_consistency(project)
    paper_ok = step_paper(project, state)
    if paper_ok and workflow_ok:
        delivered = step_delivery(project)
        if delivered:
            step_package(project, args.keep)
    elif not paper_ok:
        record("SKIP", "complete 9 / package.py", "无 PDF，交付与打包无法执行")

    print("\n===== 冒烟汇总 =====")
    for status, name, detail in RESULTS:
        print(f"{status:4} {name}")
    failed = [row for row in RESULTS if row[0] == "FAIL"]
    skipped = [row for row in RESULTS if row[0] == "SKIP"]
    print(f"\n合计 {len(RESULTS)} 步：PASS {len(RESULTS) - len(failed) - len(skipped)}，"
          f"SKIP {len(skipped)}，FAIL {len(failed)}")
    if args.keep:
        print(f"保留临时项目：{project}")
    else:
        shutil.rmtree(workdir, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
