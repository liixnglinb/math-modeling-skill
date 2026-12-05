"""Package a finished project into a Desktop deliverable and self-check it.

Creates two folders on the desktop:
  参赛作品/    the clean submission: 参赛论文.pdf + 支撑材料.zip
  建模过程存档/  the full project archive (kept internally, NOT submitted)

Usage:
    python scripts/package.py 项目目录 --desktop 桌面路径 [--identity 张三,某大学]

The self-check reports file sizes, anonymity leaks, leftover AI-tool wording,
debug residue (TODO/FIXME), machine-local absolute paths, PDF metadata, and
whether the mandated AI declaration is present. The zip uses a strict whitelist
and pure-Chinese top-level folders (源程序/计算结果/论文图表/自查数据): process drafts,
logs, build output, preview PNGs, .html figure sources and raw problem attachments
(both 附件* and English Data01_* style names) stay out, and nothing outside the
whitelist gets in. It prints a manifest with per-file sizes plus a "未进包" list
with reasons, and lists review leads; it never deletes the official AI disclosure.
See references/submission.md.
"""

import argparse
import fnmatch
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

MAX_BYTES = 20_000_000
PAPER_NAME = "参赛论文.pdf"
SUPPORT_NAME = "支撑材料.zip"
AI_DETAIL_NAME = "AI工具使用详情.pdf"
# 支撑材料.zip 一级大文件夹强制纯中文（二级及以下子目录与文件名不限中英文）。
TOP_FOLDER_ZH = {"src": "源程序", "results": "计算结果", "figures": "论文图表", "data": "自查数据"}
# 过程与审稿文件：白名单打包的强制排除项，一律不进支撑材料。
PROCESS_NAMES = {"problem.md", "data.md", "model_plan.md", "routes.md", "claim-evidence.md",
                 "audit.json", "paper-audit.json", "review.md", "rebuttal.md", "delivery.md",
                 "originality.json", "workflow-state.json"}
# 赛题原始附件数据按国赛规定不重复提交：按中英文常见命名启发式拦截，人工仍需核对。
# 英文名（Data01_*.csv、dataset2.xlsx、input3.dat）与中文名（附件1.csv、赛题数据.xlsx）同等处理。
RAW_DATA_NAME = re.compile(
    r"^(?:附件|赛题|题目原始|raw[_-]?attachment"
    r"|(?:data|dataset|input|attachment)[-_ ]?\d+)", re.I)
# 制图中间文件：流程图/路线图的 HTML 模板与渲染源只用于生成图，交 PNG/PDF 成图即可。
INTERMEDIATE_SUFFIX = {".html", ".htm"}
# 环境与依赖目录：虚拟环境、包缓存、仓库元数据都不是交付物，支撑材料与过程存档都不收。
ENV_DIRS = {".venv", "venv", "env", "node_modules", ".git", ".mypy_cache",
            ".pytest_cache", ".ipynb_checkpoints", "__pycache__"}
# 非专业命名：版本堆砌、生成痕迹、占位词（文件名与目录名都查）。
FILENAME_BAD = re.compile(
    r"assistant|prompt|generated|final|最终版|最终稿|(?<![A-Za-z0-9])v\d+(?![0-9])", re.I)
# 代码调试残留与暴露本机用户名的绝对路径。
CODE_RESIDUE = re.compile(r"\b(?:TODO|FIXME|XXX|HACK)\b")
LOCAL_PATH = re.compile(r"(?:[A-Za-z]:[\\/]+Users[\\/]+|/Users/|/home/)[^\\/\s\"'<>|]+")
# AI tool names / machine phrasing that should not linger in the submission.
AI_WORDING = re.compile(
    r"chatgpt|gpt-[34]|openai|claude|anthropic|copilot|gemini|deepseek|kimi|"
    r"豆包|doubao|文心一言|通义千问|(?<![A-Za-z0-9_])cursor(?![A-Za-z0-9_])|"
    r"as an ai|large language model|"
    r"作为一个(?:ai|语言模型)|由人工智能生成|本文由ai|"
    r"generated (?:by|with)|auto[- ]?generated|ai[- ]?generated", re.I)
# Official, mandated wording that must NOT be treated as a leak.
OFFICIAL_AI = re.compile(r"AI\s*工具使用(声明|详情|说明|记录|情况)|AI\s*使用(声明|详情|说明)")
AI_STATEMENT_SECTION = re.compile(
    r"^[ \t]*AI[ \t]*工具使用声明[ \t]*\n(?P<body>.*?)(?=^[ \t]*参考文献[ \t]*$)", re.M | re.S)
AI_STATEMENT = re.compile(
    r"本参赛队在竞赛过程中(?:"
    r"(?P<used>使用了AI工具，主要用于[^。]{1,80}，详细使用情况见支撑材料。)|未使用任何AI工具。)")
# Files the rules explicitly require us to submit: their names/labels may legitimately say "AI".
AI_DISCLOSURE_WHITELIST = {AI_DETAIL_NAME, "ai-use-log.md"}
TEXT_SUFFIX = {".py", ".md", ".txt", ".csv", ".json", ".tex", ".dot"}
META_FIELDS = ("author", "creator", "producer", "title", "subject", "keywords")
# 裸缩写单独查：AI 只认大写（代码里的变量 ai 不算），gpt 大小写都算（solver_gpt.py 就是痕迹）。
AI_BARE = re.compile(r"(?<![A-Za-z])AI(?![A-Za-z])")
GPT_BARE = re.compile(r"(?<![A-Za-z])gpt(?![A-Za-z])", re.I)


def ai_matches(text):
    """AI 痕迹的全部命中：工具名（忽略大小写）+ 裸 AI + 裸 gpt。"""
    return [*AI_WORDING.finditer(text), *AI_BARE.finditer(text), *GPT_BARE.finditer(text)]


def paper_ai_statement(text):
    """Return the recognized section and its declared usage, valid wording only."""
    section = AI_STATEMENT_SECTION.search(text)
    if section:
        wording = AI_STATEMENT.fullmatch(re.sub(r"\s+", "", section["body"]))
        if wording:
            return section, "used" if wording["used"] else "unused"
    return None, None


def scan_text(text, identity, *, paper=False):
    hits = []
    statement = paper_ai_statement(text)[0] if paper else None
    for match in ai_matches(text):
        if statement and match.re == AI_BARE and statement.start("body") <= match.start() < statement.end("body"):
            continue
        line_start = text.rfind("\n", 0, match.start()) + 1
        line = text[line_start:match.end() + 40]
        if OFFICIAL_AI.search(line):
            continue  # the mandated declaration is legitimate
        hits.append(("ai_wording", match.group(), line.strip()[:80]))
    for word in identity:
        for match in re.finditer(re.escape(word), text):
            line_start = text.rfind("\n", 0, match.start()) + 1
            hits.append(("identity", word, text[line_start:match.end() + 40].strip()[:80]))
    return hits


def pdf_text_and_meta(path, *, page_separator="\n"):
    """读 PDF 正文与元数据：优先 PyMuPDF，没装时退回 poppler 的 pdftotext/pdfinfo。"""
    try:
        import pymupdf
        with pymupdf.open(path) as doc:
            text = page_separator.join(page.get_text() for page in doc)
            meta = {k: v for k, v in (doc.metadata or {}).items() if v}
        return text, meta
    except ImportError:
        import subprocess
        text_res = subprocess.run(
            ["pdftotext", "-enc", "UTF-8", str(path), "-"],
            capture_output=True, encoding="utf-8", errors="replace", check=False)
        text = text_res.stdout if text_res.returncode == 0 else ""
        info_res = subprocess.run(
            ["pdfinfo", str(path)], capture_output=True, encoding="utf-8", errors="replace", check=False)
        meta = {}
        if info_res.returncode == 0:
            for line in info_res.stdout.splitlines():
                if ":" not in line:
                    continue
                key, value = line.split(":", 1)
                key = key.strip().lower()
                value = value.strip()
                if value and key in {"title", "author", "subject", "keywords",
                                     "creator", "producer"}:
                    meta[key] = value
        return text, meta


def excluded_rel(rel):
    """存档也排除的临时/冗余产物（相对项目根的 posix 路径）。"""
    parts = rel.split("/")
    if any(p in ENV_DIRS for p in parts):
        return True
    if "__pycache__" in parts or rel.endswith(".pyc") or parts[-1] == ".DS_Store":
        return True
    if re.fullmatch(r"build/_[^/]*\.png", rel):
        return True
    if re.fullmatch(r"figures/_v_[^/]*\.png", rel):
        return True
    if re.match(r"logs/[^/]+-artifacts/before/", rel):
        return True
    return False


def support_excluded(rel):
    """支撑材料白名单之外的强制排除项：过程稿、日志、构建产物、调试图、缓存、赛题原始数据、制图中间文件。"""
    return support_exclusion_reason(rel) is not None


def support_exclusion_reason(rel):
    """排除原因（None 表示保留）。打包时随清单打印，让人一眼看清哪些东西没进包、为什么。"""
    if excluded_rel(rel):
        return "临时/调试产物"
    parts = rel.split("/")
    name = parts[-1]
    if "build" in parts or "logs" in parts:
        return "构建/日志目录"
    if any(part.endswith("-artifacts") for part in parts[:-1]):
        return "审稿快照"
    if name in PROCESS_NAMES or fnmatch.fnmatch(name, "coverage.*"):
        return "过程稿"
    if name.endswith(".png") and name.startswith("_"):
        return "调试图"
    suffix = Path(name).suffix.lower()
    if suffix in INTERMEDIATE_SUFFIX or (
            parts[0] in {"figures", TOP_FOLDER_ZH["figures"]} and suffix not in {".png", ".pdf"}):
        return "制图中间文件（只交成图）"
    if RAW_DATA_NAME.match(name):
        return "赛题原始附件"
    return None


def collect_support(project):
    """严格白名单：最终源程序、关键结果、论文图表、自查数据与官方 AI 详情，其余一律不进。

    返回 (保留文件, [(相对路径, 排除原因)])，第二项用于在清单里交代被排除的内容。
    """
    files = []
    for folder in TOP_FOLDER_ZH:
        root = project / folder
        if root.is_dir():
            files.extend(p for p in root.rglob("*") if p.is_file())
    # 根目录的最终求解脚本与关键结果文件（赛题输入 network.json/demand.csv 等不在其列）。
    files.extend(project.glob("*.py"))
    if (project / "results.json").is_file():
        files.append(project / "results.json")
    ai_detail = project / AI_DETAIL_NAME
    if ai_detail.is_file():
        files.append(ai_detail)
    kept, skipped = [], []
    for f in sorted(set(files)):
        rel = f.relative_to(project).as_posix()
        reason = support_exclusion_reason(rel)
        if reason:
            skipped.append((rel, reason))
        else:
            kept.append(f)
    return kept, skipped


def human_size(num):
    """清单里标注体积，方便一眼看出是否混进了几 MB 的原始数据。"""
    if num >= 1e6:
        return f"{num / 1e6:.2f} MB"
    if num >= 1e3:
        return f"{num / 1e3:.0f} KB"
    return f"{num} B"


def support_arcname(rel):
    """zip 内路径：一级大文件夹映射为纯中文，根目录脚本/结果归入对应中文目录。"""
    parts = rel.split("/")
    if parts[0] in TOP_FOLDER_ZH:
        return "/".join([TOP_FOLDER_ZH[parts[0]], *parts[1:]])
    if rel.endswith(".py"):
        return "源程序/" + rel
    if rel == "results.json":
        return "计算结果/" + rel
    return rel  # AI工具使用详情.pdf 等官方固定名文件留在压缩包根


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--desktop", type=Path, required=True)
    parser.add_argument("--identity", default="", help="逗号分隔的姓名/校名等身份关键词")
    args = parser.parse_args()

    project = args.project.resolve()
    desktop = args.desktop.expanduser().resolve()
    identity = [w.strip() for w in args.identity.split(",") if w.strip()]
    # 桌面目录落在项目里会让“过程存档”把自己拷进去、无限递归，直接拦下。
    if desktop == project or project in desktop.parents:
        parser.exit(2, f"--desktop 不能放在项目目录内（会被过程存档递归拷贝）：{desktop}\n")
    paper = project / "build" / "paper.pdf"
    if not paper.is_file():
        parser.exit(2, f"Missing compiled paper: {paper}\nRun paper.py first.\n")

    support_files, support_skipped = collect_support(project)
    support_entries = {}
    for path in support_files:
        arcname = support_arcname(path.relative_to(project).as_posix())
        key = arcname.casefold()
        if key in support_entries:
            _, previous = support_entries[key]
            parser.exit(2, f"支撑材料内路径重复 {arcname}（{previous}、{path}）\n")
        support_entries[key] = (arcname, path)

    submit = desktop / "参赛作品"
    archive = desktop / "建模过程存档"
    for folder in (submit, archive):
        if folder.exists():
            parser.exit(2, f"Already exists, move it away first: {folder}\n")
    submit.mkdir(parents=True)
    archive.mkdir(parents=True)

    findings = []

    # 1. Submission copy: paper PDF.
    submit_paper = submit / PAPER_NAME
    shutil.copyfile(paper, submit_paper)

    # 2. Supporting materials zip：白名单收集 + 一级大文件夹纯中文映射。
    has_ai_detail = any(arcname == AI_DETAIL_NAME for arcname, _ in support_entries.values())
    zip_path = submit / SUPPORT_NAME
    manifest = []
    if support_files:
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            for arcname, f in support_entries.values():
                z.write(f, arcname)
                manifest.append({"name": arcname, "bytes": f.stat().st_size})
        manifest.sort(key=lambda item: item["name"])
    else:
        print("No supporting materials found; paper appendix should state 本论文没有支撑材料.")

    # 3. Full process archive (kept internally, not submitted).
    # 临时渲染图、pycache 与冗余历史 before/ 快照不进存档，避免存档膨胀。
    def archive_ignore(folder, names):
        base = Path(folder).resolve().relative_to(project)
        return {name for name in names
                if excluded_rel((base / name).as_posix())}

    shutil.copytree(project, archive, dirs_exist_ok=True, ignore=archive_ignore)

    # 4. Self-checks.
    for label, path in (("参赛论文.pdf", submit_paper), ("支撑材料.zip", zip_path)):
        if path.is_file() and path.stat().st_size > MAX_BYTES:
            findings.append(("size", label, f"{path.stat().st_size / 1e6:.1f} MB 超过 20MB"))

    text, meta = pdf_text_and_meta(submit_paper)
    if meta.get("author", "").strip():
        findings.append(("anonymity", "PDF author 元数据", meta["author"]))
    for kind, value, ctx in scan_text(text, identity, paper=True):
        findings.append((kind, "参赛论文.pdf", ctx))
    # 元数据也要查：Creator/Producer 里常留下工具名或“最终版”字样。
    for field in META_FIELDS:
        value = (meta.get(field) or "").strip()
        if not value or field == "author":
            continue
        hit = ai_matches(value) or re.search(r"final|最终版|最终稿", value, re.I)
        if hit:
            findings.append(("metadata", f"PDF {field}", value[:80]))
    _, declared_ai = paper_ai_statement(text)
    if declared_ai is None:
        findings.append(("review", "AI 使用声明", "论文参考文献前未识别到模板声明，请按当届规则核对"))
    elif declared_ai == "unused" and has_ai_detail:
        findings.append(("review", AI_DETAIL_NAME, "论文声明未使用 AI，但支撑材料有详情文件，请核对实际分工"))

    # 文件名与目录名也要查（官方要求的 AI 披露文件走白名单）：
    # AI/工具名、assistant/prompt/generated、v1/v2/final/最终版 等非专业命名一律拦截。
    for path in (submit_paper, zip_path):
        hit = ai_matches(path.name) or FILENAME_BAD.search(path.name)
        if hit:
            findings.append(("filename", path.name, "文件名带 AI/版本堆砌等字样，提交前改名"))
    for item in manifest:
        parts = item["name"].split("/")
        if parts[-1] in AI_DISCLOSURE_WHITELIST:
            continue
        for part in parts:
            hit = ai_matches(part) or FILENAME_BAD.search(part)
            if hit:
                findings.append(("filename", item["name"],
                                 f"路径成分“{part}”带 AI/非专业命名，提交前改名"))
                break

    for arcname, f in support_entries.values():
        if f.suffix.lower() in TEXT_SUFFIX and f.name not in AI_DISCLOSURE_WHITELIST:
            content = f.read_text(encoding="utf-8", errors="replace")
            for kind, value, ctx in scan_text(content, identity):
                findings.append((kind, f"支撑材料/{arcname}", ctx))
            for match in CODE_RESIDUE.finditer(content):
                line_start = content.rfind("\n", 0, match.start())
                findings.append(("debug_residue", f"支撑材料/{arcname}",
                                 content[line_start:match.end() + 40].strip()[:80]))
            for match in LOCAL_PATH.finditer(content):
                findings.append(("local_path", f"支撑材料/{arcname}",
                                 f"暴露本机用户名的绝对路径：{match.group()[:60]}，改为相对路径"))
        elif f.suffix.lower() == ".pdf":
            # 支撑材料里的 PDF 同样查元数据；AI 详情正文谈 AI 属合规，只查属性不查正文。
            try:
                _, smeta = pdf_text_and_meta(f)
            except Exception:
                continue
            for field in META_FIELDS:
                value = (smeta.get(field) or "").strip()
                if not value:
                    continue
                if ai_matches(value) or FILENAME_BAD.search(value) or any(
                        w in value for w in identity):
                    findings.append(("metadata", f"支撑材料/{arcname} 的 {field}", value[:80]))
    if not has_ai_detail and declared_ai != "unused":
        findings.append(("review", AI_DETAIL_NAME, "如实际使用了 AI，请在支撑材料根目录附使用详情"))

    # 5. Report.
    report = {
        "submission_folder": str(submit), "archive_folder": str(archive),
        "paper_mb": round(submit_paper.stat().st_size / 1e6, 2),
        "support_files": len(support_files), "ai_detail_present": has_ai_detail,
        "zip_manifest": manifest,
        "zip_skipped": [{"name": rel, "reason": reason} for rel, reason in support_skipped],
        "findings": [{"type": k, "where": w, "detail": d} for k, w, d in findings],
        "reminder": "定稿后先生成 MD5 再上传一致文件，之后不要再改动；身份与 AI 痕迹命中请人工核对。",
    }
    (archive / "提交自检报告.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"提交版: {submit}")
    print(f"过程存档: {archive}")
    print(f"论文 {report['paper_mb']} MB；支撑材料文件 {len(support_files)} 个"
          f"；另有 {len(support_skipped)} 个未进包。")
    if manifest:
        total_mb = sum(item["bytes"] for item in manifest) / 1e6
        print(f"\n支撑材料.zip 清单（{len(manifest)} 个文件，{total_mb:.2f} MB，请逐项确认无多余文件）：")
        groups = {}
        for item in manifest:
            top = item["name"].split("/")[0] if "/" in item["name"] else "（根目录）"
            groups.setdefault(top, []).append(item)
        for top, items in groups.items():
            print(f"  {top}/（{len(items)}）")
            for item in items:
                print(f"    {item['name']}（{human_size(item['bytes'])}）")
    if support_skipped:
        visible = sorted(support_skipped, key=lambda item: (item[1], item[0]))[:12]
        print(f"\n未进包 {len(support_skipped)} 个（成图交 PNG/PDF、原始附件不重复提交）：")
        for rel, reason in visible:
            print(f"  - {rel} —— {reason}")
        if len(support_skipped) > len(visible):
            print(f"  …另有 {len(support_skipped) - len(visible)} 个同类文件")
        if any(RAW_DATA_NAME.match(Path(rel).name) for rel, _ in support_skipped):
            print("  提示：英文命名的赛题附件（如 Data01_*.csv）同样按规则排除；"
                  "若其中有你二次加工过的数据，改个中文名放进“自查数据”即可重新入包。")
    if findings:
        print(f"\n待核对 {len(findings)} 项：")
        for k, w, d in findings:
            print(f"  [{k}] {w}: {d}")
    else:
        print("\n自检未发现问题。仍请按 submission.md 清单逐项人工确认后再上传。")


if __name__ == "__main__":
    main()
