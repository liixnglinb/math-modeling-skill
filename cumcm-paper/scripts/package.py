"""Package a finished project into a Desktop deliverable and self-check it.

Creates two folders on the desktop:
  参赛作品/    the clean submission: 参赛论文.pdf + 支撑材料.zip
  建模过程存档/  the full project archive (kept internally, NOT submitted)

Usage:
    python scripts/package.py 项目目录 --desktop 桌面路径 [--identity 张三,某大学]

The self-check reports file sizes, anonymity leaks, leftover AI-tool wording,
and whether the mandated AI declaration is present. It lists review leads and
never deletes the official AI disclosure. See references/submission.md.
"""

import argparse
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

MAX_BYTES = 20_000_000
# AI tool names / machine phrasing that should not linger in the submission.
AI_WORDING = re.compile(
    r"chatgpt|gpt-[34]|openai|claude|anthropic|copilot|gemini|deepseek|kimi|"
    r"豆包|doubao|文心一言|通义千问|cursor|as an ai|large language model|"
    r"作为一个(?:ai|语言模型)|由人工智能生成|本文由ai", re.I)
# Official, mandated wording that must NOT be treated as a leak.
OFFICIAL_AI = re.compile(r"AI\s*工具使用(声明|详情|说明|记录|情况)|AI\s*使用(声明|详情|说明)")
# Files the rules explicitly require us to submit: their names/labels may legitimately say "AI".
AI_DISCLOSURE_WHITELIST = {"AI工具使用详情.pdf", "ai-use-log.md"}
TEXT_SUFFIX = {".py", ".md", ".txt", ".csv", ".json", ".tex", ".dot"}
META_FIELDS = ("author", "creator", "producer", "title", "subject", "keywords")
# 裸缩写单独查：AI 只认大写（代码里的变量 ai 不算），gpt 大小写都算（solver_gpt.py 就是痕迹）。
AI_BARE = re.compile(r"(?<![A-Za-z])AI(?![A-Za-z])")
GPT_BARE = re.compile(r"(?<![A-Za-z])gpt(?![A-Za-z])", re.I)


def ai_matches(text):
    """AI 痕迹的全部命中：工具名（忽略大小写）+ 裸 AI + 裸 gpt。"""
    return [*AI_WORDING.finditer(text), *AI_BARE.finditer(text), *GPT_BARE.finditer(text)]


def scan_text(text, identity):
    hits = []
    for match in ai_matches(text):
        line_start = text.rfind("\n", 0, match.start())
        line = text[line_start:match.end() + 40]
        if OFFICIAL_AI.search(line):
            continue  # the mandated declaration is legitimate
        hits.append(("ai_wording", match.group(), line.strip()[:80]))
    for word in identity:
        for match in re.finditer(re.escape(word), text):
            line_start = text.rfind("\n", 0, match.start())
            hits.append(("identity", word, text[line_start:match.end() + 40].strip()[:80]))
    return hits


def pdf_text_and_meta(path):
    import pymupdf
    with pymupdf.open(path) as doc:
        text = "\n".join(page.get_text() for page in doc)
        meta = {k: v for k, v in (doc.metadata or {}).items() if v}
    return text, meta


def excluded_rel(rel):
    """打包与存档一律排除的临时/冗余产物（相对项目根的 posix 路径）。"""
    parts = rel.split("/")
    if "__pycache__" in parts or rel.endswith(".pyc"):
        return True
    if re.fullmatch(r"build/_[^/]*\.png", rel):
        return True
    if re.fullmatch(r"figures/_v_[^/]*\.png", rel):
        return True
    if re.match(r"logs/[^/]+-artifacts/before/", rel):
        return True
    return False


def collect_support(project):
    """Source code, results, figures, own data, and the AI detail sheet."""
    files = []
    for folder in ("src", "results", "figures", "data"):
        root = project / folder
        if root.is_dir():
            files.extend(p for p in root.rglob("*") if p.is_file())
    for pattern in ("*.py",):
        files.extend(project.glob(pattern))
    for name in ("AI工具使用详情.pdf",):
        if (project / name).is_file():
            files.append(project / name)
    return sorted({f for f in set(files)
                   if not excluded_rel(f.relative_to(project).as_posix())})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--desktop", type=Path, required=True)
    parser.add_argument("--identity", default="", help="逗号分隔的姓名/校名等身份关键词")
    args = parser.parse_args()

    project = args.project.resolve()
    desktop = args.desktop.expanduser().resolve()
    identity = [w.strip() for w in args.identity.split(",") if w.strip()]
    paper = project / "build" / "paper.pdf"
    if not paper.is_file():
        parser.exit(2, f"Missing compiled paper: {paper}\nRun paper.py first.\n")

    submit = desktop / "参赛作品"
    archive = desktop / "建模过程存档"
    for folder in (submit, archive):
        if folder.exists():
            parser.exit(2, f"Already exists, move it away first: {folder}\n")
    submit.mkdir(parents=True)
    archive.mkdir(parents=True)

    findings = []

    # 1. Submission copy: paper PDF.
    submit_paper = submit / "参赛论文.pdf"
    shutil.copyfile(paper, submit_paper)

    # 2. Supporting materials zip with clean internal names.
    support_files = collect_support(project)
    has_ai_detail = any(f.name == "AI工具使用详情.pdf" for f in support_files)
    zip_path = submit / "支撑材料.zip"
    if support_files:
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            for f in support_files:
                z.write(f, f.relative_to(project).as_posix())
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
    for kind, value, ctx in scan_text(text, identity):
        findings.append((kind, "参赛论文.pdf", ctx))
    # 元数据也要查：Creator/Producer 里常留下工具名或“最终版”字样。
    for field in META_FIELDS:
        value = (meta.get(field) or "").strip()
        if not value or field == "author":
            continue
        hit = ai_matches(value) or re.search(r"final|最终版|最终稿", value, re.I)
        if hit:
            findings.append(("metadata", f"PDF {field}", value[:80]))
    if not OFFICIAL_AI.search(text):
        findings.append(("review", "AI 使用声明", "论文参考文献前未找到 AI 工具使用声明，请按当届规则补上"))

    # 文件名也要查（官方要求的 AI 披露文件走白名单）。
    for path in [submit_paper, zip_path, *support_files]:
        if path.name in AI_DISCLOSURE_WHITELIST:
            continue
        hit = ai_matches(path.name) or re.search(r"final|最终版|最终稿", path.name, re.I)
        if hit:
            findings.append(("filename", str(path.name), "文件名带 AI/最终版 等字样，提交前改名"))

    for f in support_files:
        if f.suffix.lower() in TEXT_SUFFIX and f.name not in AI_DISCLOSURE_WHITELIST:
            content = f.read_text(encoding="utf-8", errors="replace")
            for kind, value, ctx in scan_text(content, identity):
                findings.append((kind, f"支撑材料/{f.name}", ctx))
    if not has_ai_detail:
        findings.append(("review", "AI工具使用详情.pdf",
                         "支撑材料未含此文件；若使用了 AI，按官方规定必须包含，否则可能取消资格"))

    # 5. Report.
    report = {
        "submission_folder": str(submit), "archive_folder": str(archive),
        "paper_mb": round(submit_paper.stat().st_size / 1e6, 2),
        "support_files": len(support_files), "ai_detail_present": has_ai_detail,
        "findings": [{"type": k, "where": w, "detail": d} for k, w, d in findings],
        "reminder": "定稿后先生成 MD5 再上传一致文件，之后不要再改动；身份与 AI 痕迹命中请人工核对。",
    }
    (archive / "提交自检报告.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"提交版: {submit}")
    print(f"过程存档: {archive}")
    print(f"论文 {report['paper_mb']} MB；支撑材料文件 {len(support_files)} 个。")
    if findings:
        print(f"\n待核对 {len(findings)} 项：")
        for k, w, d in findings:
            print(f"  [{k}] {w}: {d}")
    else:
        print("\n自检未发现问题。仍请按 submission.md 清单逐项人工确认后再上传。")


if __name__ == "__main__":
    main()
