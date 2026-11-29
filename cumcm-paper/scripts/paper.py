"""Compile a Chinese modeling paper and audit its result bindings."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory


CLAIM = re.compile(r"\{\{claim:([a-zA-Z0-9_.-]+)\}\}")
TABLE = re.compile(r"\\begin\{longtable\}.*?\\end\{longtable\}", re.S)
BODY = "<!-- cumcm:body -->"
APPENDIX = "<!-- cumcm:appendix -->"
LAYOUT = Path(__file__).resolve().parents[1] / "assets" / "layout.tex"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pointer_value(value, pointer):
    if pointer and not pointer.startswith("/"):
        raise ValueError(f"Expected a JSON Pointer, got {pointer!r}")
    if not pointer:
        return value
    for token in pointer[1:].split("/"):
        key = token.replace("~1", "/").replace("~0", "~")
        if isinstance(value, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", key):
                raise ValueError(f"Invalid array index {key!r}")
            value = value[int(key)]
        else:
            value = value[key]
    return value


def bind_paper(source, manifest):
    text = source.read_text(encoding="utf-8-sig")
    declarations = read_json(manifest)
    artifacts = {}
    bindings = {}
    if text.count(BODY) != 1 or text.count(APPENDIX) != 1:
        raise ValueError("Use exactly one body marker and one appendix marker")
    if text.index(BODY) >= text.index(APPENDIX):
        raise ValueError("The body marker must precede the appendix marker")
    if not re.search(r"^#{1,3}\s+摘\s*要\s*$", text.split(BODY)[0], re.M):
        raise ValueError("Add a Markdown 摘要 heading before the body marker")

    def replace(match):
        name = match[1]
        if name not in bindings:
            spec = declarations[name]
            root = manifest.parent.resolve()
            artifact = (root / spec["file"]).resolve()
            if not artifact.is_relative_to(root):
                raise ValueError(f"Claim {name} points outside the project")
            if artifact not in artifacts:
                artifacts[artifact] = read_json(artifact)
            value = pointer_value(artifacts[artifact], spec["key"])
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"Claim {name} must point to a finite number")
            if not spec["question"].strip() or not spec["evidence"].strip():
                raise ValueError(f"Claim {name} needs a question and verification evidence")
            precision = spec.get("format", "")
            if not re.fullmatch(r"(?:\.[0-9]{1,2}[fFeEgG]|d)?", precision):
                raise ValueError(f"Unsupported number format for {name}")
            bindings[name] = dict(spec, value=value, rendered=format(value, precision), mentions=0)
        bindings[name]["mentions"] += 1
        return bindings[name]["rendered"]

    expanded = CLAIM.sub(replace, text)
    if "{{claim:" in expanded:
        raise ValueError("Malformed claim marker")
    return expanded, bindings


def cjk_fontset():
    """中文正文字体集：优先用系统宋体/黑体（与 Word 出稿的国赛论文观感一致），
    没有就退回 fandol（笔画偏粗，只在无系统中文字体时兜底）。"""
    if Path("C:/Windows/Fonts/simsun.ttc").exists():
        return "windows"
    if Path("/System/Library/Fonts/Supplemental/Songti.ttc").exists():
        return "mac"
    return "fandol"


def run(command, workdir):
    result = subprocess.run(command, cwd=workdir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode:
        message = result.stdout.decode("utf-8", errors="replace")
        raise ValueError(f"{command[0]} failed:\n{message[-4500:]}")


def pdf_checks(pdf, aux, latex):
    import pymupdf

    pages = {}
    for section, page in re.findall(r"\\newlabel\{cumcm-(body|appendix)\}\{\{[^}]*\}\{(\d+)\}", aux):
        pages[section] = int(page)
    if pages.keys() != {"body", "appendix"}:
        raise ValueError("Could not determine body and appendix page boundaries")
    gaps, fill = None, None
    with pymupdf.open(pdf) as reader:
        count = len(reader)
        if not 1 < pages["body"] < pages["appendix"] <= count:
            raise ValueError("Expected a nonempty abstract, body and appendix")
        author = reader.metadata.get("author") or ""
        a4 = all(abs(page.mediabox.width - 595.28) < 2 and
                 abs(page.mediabox.height - 841.89) < 2 for page in reader)
        footer_numbered = all(
            bool(re.search(rf"(?:^|\n)\s*{number}\s*$", page.get_text(sort=True)))
            for number, page in enumerate(reader, 1)
        )
        # 首页三行（题目、“摘要”、首行正文）的间距与整页填充率，用于校验版式没有走形。
        cover = []
        for block in reader[0].get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                text = "".join(span["text"] for span in line["spans"]).strip()
                if text and not text.isdigit():
                    cover.append((line["bbox"][1], line["bbox"][3], text))
        cover.sort()
        if len(cover) > 8:
            head = [line for line in cover[:5] if "摘" in line[2] or "要" in line[2]]
            if head:
                head_y = min(line[0] for line in head)
                body = [line for line in cover if line[0] > head_y + 10]
                if body:
                    gaps = (round(head_y - cover[0][0], 1), round(body[0][0] - head_y, 1))
                    fill = round((max(line[1] for line in cover if line[1] < 780) - 70.87) / 700.0, 3)
    checks = {
        "abstract_one_page": pages["body"] == 2,
        "body_at_most_30_pages": pages["appendix"] - pages["body"] <= 30,
        "a4": a4,
        "within_20_megabytes": pdf.stat().st_size <= 20_000_000,
        "empty_pdf_author": not author.strip(),
        "no_generated_toc": r"\tableofcontents" not in latex,
        "continuous_footer_numbers": footer_numbered,
        "abstract_heading_tight": bool(gaps) and gaps[0] <= 34 and gaps[1] <= 28,
        "abstract_fills_page": fill is not None and fill >= 0.88,
    }
    return dict(pages=count, body_starts=pages["body"], appendix_starts=pages["appendix"],
                cover_gaps=gaps, cover_fill=fill, checks=checks)


def project_dependencies(recorder, project, temporary):
    files = set()
    for line in recorder.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("INPUT "):
            path = (project / line[6:]).resolve()
            if path.is_relative_to(project) and not path.is_relative_to(temporary) and path.is_file():
                files.add(path)
    return {path.relative_to(project).as_posix(): digest(path) for path in sorted(files)}


def compile_paper(source, manifest, out, check):
    expanded, bindings = bind_paper(source, manifest)
    files = {name: out / name for name in ("paper.md", "paper.tex", "paper.pdf")}
    report = out / "paper-audit.json"
    if source.resolve() in files.values():
        raise ValueError("Use an output directory separate from the paper source")
    snapshot = {"claims": bindings, "source_sha256": digest(source)}
    if check:
        previous = read_json(report)
        changed = [key for key, value in snapshot.items() if previous[key] != value]
        changed.extend(name for name, path in files.items() if digest(path) != previous["files"][name])
        for name, checksum in previous.get("dependencies", {}).items():
            path = (source.parent / name).resolve()
            if not path.is_relative_to(source.parent) or not path.is_file() or digest(path) != checksum:
                changed.append(name)
        if changed:
            raise ValueError("Paper changed; recompile and review: " + ", ".join(changed))
        return previous

    annotated = expanded.replace(BODY, r"\clearpage\label{cumcm-body}")
    annotated = annotated.replace(APPENDIX, r"\clearpage\label{cumcm-appendix}")
    # 参考文献正文用小一号排（标题仍按正文字号），避免只余两三行被推到新页、留下近空白页。
    if r"\section*{参考文献}" in annotated:
        annotated = annotated.replace(r"\section*{参考文献}",
                                      "\\section*{参考文献}\\begingroup\\small", 1)
        annotated = annotated.replace(r"\clearpage\label{cumcm-appendix}",
                                      "\\endgroup\n\\clearpage\\label{cumcm-appendix}", 1)
    # 小表不跨页：行数不多的 longtable 前加 \needspace，空间不够就整表推到下一页，
    # 避免“表头+一两行”被撕到下一页。（必须作用在 pandoc 生成的 tex 上，markdown 里没有 longtable）
    with TemporaryDirectory(prefix="cumcm-paper-", dir=source.parent) as temp:
        folder = Path(temp)
        markdown, tex = folder / "paper.md", folder / "paper.tex"
        markdown.write_text(annotated, encoding="utf-8")
        run(["pandoc", str(markdown), "-s", "-f", "markdown-smart", "-t", "latex",
             "-V", "documentclass=ctexart", "-V", "classoption=zihao=-4",
             "-V", "classoption=fontset=" + cjk_fontset(),
             "-V", "papersize=a4",
             "-V", "geometry:margin=2.5cm", "-V", "date=", "--syntax-highlighting=none",
             "-H", str(LAYOUT), "-o", str(tex)], source.parent)
        tex_text = tex.read_text(encoding="utf-8")
        # 摘要标题改为专用命令：四号黑体居中、段前不留 section 的大空白（对齐优秀论文首页）。
        tex_text = re.sub(r"\\section\{\s*摘\s*要\s*\}(\\label\{[^}]*\})?", r"\\cumcmabstract",
                          tex_text, count=1)
        # 摘要使用独立的行距，摘要结束（正文标记前）要收回分组。
        tex_text = tex_text.replace(r"\clearpage\label{cumcm-body}",
                                    "\\par\\endgroup\n\\clearpage\\label{cumcm-body}", 1)
        # “关键词”行与摘要正文左对齐、不缩进（缩进只用于正文段落）。
        tex_text = tex_text.replace("\n\n\\textbf{关键词}", "\n\n\\noindent\\textbf{关键词}")
        # 小表不跨页：空间不够整表推到下一页，避免“表头 + 一两行”被撕开。
        def keep_table(match):
            rows = match.group(0).count("\\\\")
            if rows > 18:
                return match.group(0)
            return "\\needspace{%.1fcm}\n%s" % (min(0.5 * rows + 1.5, 5.2), match.group(0))

        tex_text = TABLE.sub(keep_table, tex_text)
        # 三线表左右线一律顶到版心：给 longtable 加 \extracolsep{\fill}，短表也撑满整行。
        tex_text = tex_text.replace(r"\begin{longtable}[]{@{}",
                                    r"\begin{longtable}[]{@{\extracolsep{\fill}}")
        # 表头与单元格一律居中：把 pandoc 生成的 l/c/r 列声明统一换成 c。
        LT_SPEC = re.compile(r"\\begin\{longtable\}\[\]\{@\{\\extracolsep\{\\fill\}\}\}([lcr]+)@\{\}")

        def center_columns(match):
            return ("\\begin{longtable}[]{@{\\extracolsep{\\fill}}" +
                    "c" * len(match.group(1)) + "@{}}")

        tex_text = LT_SPEC.sub(center_columns, tex_text)
        tex.write_text(tex_text, encoding="utf-8")
        command = ["xelatex", "-no-shell-escape", "-halt-on-error", "-interaction=nonstopmode", "-recorder",
                   "-output-directory=" + folder.name, f"{folder.name}/{tex.name}"]
        for _ in range(2):
            run(command, source.parent)
        pdf = folder / "paper.pdf"
        structure = pdf_checks(pdf, (folder / "paper.aux").read_text(encoding="utf-8"),
                               tex.read_text(encoding="utf-8"))
        dependencies = project_dependencies(folder / "paper.fls", source.parent, folder)
        out.mkdir(parents=True, exist_ok=True)
        files["paper.md"].write_text(expanded, encoding="utf-8")
        files["paper.tex"].write_bytes(tex.read_bytes())
        files["paper.pdf"].write_bytes(pdf.read_bytes())
    audit = dict(snapshot, **structure, dependencies=dependencies,
                 files={name: digest(path) for name, path in files.items()})
    report.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("claims", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        result = compile_paper(args.source.resolve(), args.claims.resolve(), args.out.resolve(), args.check)
    except (OSError, ValueError, KeyError, IndexError, TypeError, ImportError) as exc:
        parser.exit(2, f"{exc}\n")
    failures = [name for name, passed in result["checks"].items() if not passed]
    print(f"Pages: {result['pages']}. Bound values: {len(result['claims'])}.")
    if failures:
        parser.exit(1, "Review required: " + ", ".join(failures) + "\n")


if __name__ == "__main__":
    main()
