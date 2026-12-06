"""Compile a Chinese modeling paper and audit its result bindings.

工具链按可用性自动降级，不会因为缺 pandoc / xelatex / PyMuPDF 就退回无排版交付：

  排版入口  Markdown(+pandoc) 或直通 .tex（`--input-format tex`，缺 pandoc 时用）
  LaTeX 引擎  xelatex → lualatex（缺 ctex 时用 assets/layout_lualatex.tex）
  PDF 校验  PyMuPDF → poppler（pdfinfo / pdftotext / pdftoppm）
"""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

try:  # 同目录脚本；被当包导入时也不至于中断
    import quality_gate
except ImportError:  # pragma: no cover
    quality_gate = None
try:
    import consistency_check
except ImportError:  # pragma: no cover
    consistency_check = None


CLAIM = re.compile(r"\{\{claim:([a-zA-Z0-9_.-]+)\}\}")
TABLE = re.compile(r"\\begin\{longtable\}.*?\\end\{longtable\}", re.S)
BODY = "<!-- cumcm:body -->"
APPENDIX = "<!-- cumcm:appendix -->"
ASSETS = Path(__file__).resolve().parents[1] / "assets"
LAYOUT = ASSETS / "layout.tex"
LAYOUT_FALLBACK = ASSETS / "layout_lualatex.tex"
APPENDIX_LAYOUT = ASSETS / "appendix.tex"
# 摘要与结论里最常见的“有气势、没信息”的说法，出现即提示补数字或删句。
EMPTY_PHRASES = ("显著提升", "大幅改善", "极大提高", "极具鲁棒性", "完美解决", "全面优于",
                 "非常有效", "效果良好", "综上所述", "众所周知")

# ---- 未绑定裸数字扫描（paper.py 与 workflow.py 共用同一套过滤）----
# 不算漏绑：年份（2026）、章节/图表/公式编号（图 3、5.1 节、（1））、通用数学常数
# （π≈3.14、g=9.8）、题给/已知设定常量；必须绑定：带结果语境的数值、小数与百分比。
NUM_TOKEN = re.compile(r"\d+(?:\.\d+)?\s*%?")
NUMBER_LABEL = re.compile(r"(?:图|表|式|问题|问|第|章|节|版本|Q|v)\s*[（(]?$")
RESULT_CUE = re.compile(r"(元|万元|kWh|kW|km|kg|小时|分钟|秒|毫秒|误差|耗时|费用|成本|"
                        r"降幅|提升|节省|节约|准确|覆盖|收益|得分|评分|利润)")
GIVEN_CUE = re.compile(r"题给|题目|已知|给定|设定|常数|上限|下限|额定")
SAMPLING_SETTING = re.compile(
    r"按\s*\d+(?:\.\d+)?\s*%\s*的比例\s*(?:不放回|有放回|重复|随机)*抽样")
MATH_CONSTANTS = {"3.14", "3.1416", "3.14159", "3.1415926", "2.718", "2.71828",
                  "1.414", "1.41421", "0.618", "1.618", "9.8", "9.81"}


def handwritten_numbers(text):
    """返回疑似未绑定的结果数字 [{value, context}]。

    先去掉 claim 绑定、公式、区间与模糊值，再按语境过滤：
    编号/年份/常数/题给设定跳过；其余小数与百分比结合语境保留；
    裸整数只有带单位或结果词（费用/误差/降幅……）才算漏绑。
    """
    body = CLAIM.sub("", text)
    body = re.sub(r"\$[^$]*\$|\\\[.*?\\\]", "", body)
    body = SAMPLING_SETTING.sub("按预设比例抽样", body)
    body = re.sub(r"\d+(?:\.\d+)?\s*%?\s*[–—~\-至到]\s*\d+(?:\.\d+)?\s*%?", "", body)
    body = re.sub(r"[约±<>≤≥]\s*\d+(?:\.\d+)?\s*%?", "", body)
    hits = []
    for match in NUM_TOKEN.finditer(body):
        raw = match.group().strip()
        value = raw.rstrip("%").strip()
        percent = raw.endswith("%")
        before = body[max(0, match.start() - 10):match.start()]
        after = body[match.end():match.end() + 10]
        if NUMBER_LABEL.search(before) or before.endswith(("（", "(")):
            continue  # 图 3 / 表 2 / 式 (4) / 问题 2 / 第 5 / （1）
        if before.endswith(("：", ":")) or re.match(r"^\s*[：:]", after):
            continue  # 时刻 6:00 / 12:00
        if re.match(r"^\s*(章|节|问|年|月|日|个|分钟时段|时段)", after):
            continue  # 5.1 节 / 2026 年 / 144 个 / 10 分钟时段（离散设定）
        if GIVEN_CUE.search(before[-6:]) or re.search(r"取\s*$", before):
            continue  # 题给波长 450 nm / 已知效率 0.9
        if not percent and value in MATH_CONSTANTS:
            continue
        if not percent and "." not in value:
            number = int(value)
            if 1900 <= number <= 2100 and not RESULT_CUE.search(before + after):
                continue  # 年份
            if not RESULT_CUE.search(before + after):
                continue  # 无结果语境的裸整数（计数/编号）不视为漏绑
        context = body[max(0, match.start() - 12):match.end() + 12].replace("\n", " ").strip()
        hits.append({"value": raw, "context": context})
    return hits



def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


# ---- 中文引号规范化：成对直引号/错配右引号 → 标准弯引号；代码与公式不动 ----
# YAML frontmatter 里的 "..." 是语法引号（如 title: "..."），绝不能动：
# 改成弯引号后 pandoc 会把它们当正文引号排进标题，封面间距立刻跑偏。
QUOTE_PROTECTED = re.compile(
    r"\A---[ \t]*\n.*?\n---[ \t]*(?:\n|\Z)"
    r"|^(?P<fence>`{3,}|~{3,})[^\n]*\n.*?^(?P=fence)[ \t]*(?=\n|\Z)"
    r"|`[^`\n]+`|\$\$.*?\$\$|(?<!\$)\$[^$\n]+\$(?!\$)|\\\(.*?\\\)", re.S | re.M)


def _map_unprotected(text, fn):
    """只对代码块、行内代码、公式、YAML 之外的正文应用 fn。"""
    pieces, last = [], 0
    for match in QUOTE_PROTECTED.finditer(text):
        pieces.append(fn(text[last:match.start()]))
        pieces.append(match.group(0))
        last = match.end()
    pieces.append(fn(text[last:]))
    return "".join(pieces)


def normalize_quotes(text):
    """返回 (规范化文本, 告警列表)。代码块、行内代码、公式内的引号一律不动。"""
    # 保持字符位置和换行，让一对正文引号可以跨行内代码而不会配到下一处引用。
    masked = QUOTE_PROTECTED.sub(lambda match: re.sub(r"[^\n]", " ", match.group()), text)
    chars = list(text)
    for pair in re.finditer(r'“[^”“\n]*”|”[^”“\n]+“|"[^"\n]{1,200}"', masked):
        chars[pair.start()], chars[pair.end() - 1] = "“", "”"
    warnings = []
    if "「" in masked or "」" in masked:
        warnings.append({"type": "quote_style_mixed",
                         "note": "正文混用直角引号「」：全篇统一为中文弯引号“”，"
                                 "paper.py 只自动配对直引号，直角引号请手工替换。"})
    return "".join(chars), warnings


def style_captions_markdown(text):
    """图/表题（“表 1  标题”双空格独立行）→ 五号加粗居中、无冒号的 raw LaTeX 块。

    只认双空格分隔的规范表题/图题行，正文里“表 1 给出……”这类单空格句子不动。
    """
    def wrap(match):
        kind, number, title = match.group(1), match.group(2), match.group(3).strip()
        title = re.sub(r"^[：:]\s*", "", title)
        return ("```{=latex}\n{\\centering\\small\\bfseries %s %s\\hspace{1em}%s\\par}\n```\n"
                % (kind, number, title))

    return _map_unprotected(
        text, lambda segment: re.sub(r"(?m)^(表|图)[ \t]*(\d+)[ \t]{2,}([^\n]+)$", wrap, segment))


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


def expand_claims(text, manifest):
    """把 {{claim:name}} 换成产物里的数值，并记录每个绑定的提及次数。"""
    declarations = read_json(manifest)
    artifacts = {}
    bindings = {}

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


def validate_markers(text):
    if text.count(BODY) != 1 or text.count(APPENDIX) != 1:
        raise ValueError("Use exactly one body marker and one appendix marker")
    if text.index(BODY) >= text.index(APPENDIX):
        raise ValueError("The body marker must precede the appendix marker")


def validate_markdown(text):
    validate_markers(text)
    if not re.search(r"^#{1,3}\s+摘\s*要\s*$", text.split(BODY)[0], re.M):
        raise ValueError("Add a Markdown 摘要 heading before the body marker")
    if re.search(r"^#{4,}\s+", text, re.M):
        raise ValueError("国赛版式只允许三级标题：把 #### 及更深的标题改成“（1）加粗引导词。”段落")
    # Pandoc 风格表题（单独一行“: 标题”）会被印成正文或让后续表题整体错位一位：
    # 本工具链表题一律写成表格上方单独一行“表 X  标题”，发现即拦截。
    stripped = re.sub(r"```.*?```", "", text, flags=re.S)
    stray = re.search(r"^[ \t]*:[ \t]+\S.*$", stripped, re.M)
    if stray:
        raise ValueError("检测到 Pandoc 风格表题行（“: 标题”）："
                         f"“{stray.group(0).strip()[:40]}”。表题一律写成表格上方单独一行"
                         "“表 X  标题”（两空格、无冒号），禁止混用两种表题语法。")


def bind_paper(source, manifest):
    """给 Markdown 源稿做结构校验并展开数值绑定。"""
    text = source.read_text(encoding="utf-8-sig")
    validate_markdown(text)
    return expand_claims(text, manifest)


NOTO_SERIF = "Noto Serif CJK SC"
NOTO_SANS = "Noto Sans CJK SC"
NOTO_MONO = "Noto Sans Mono CJK SC"
_FONT_CACHE = {}


def _fc_families():
    """fontconfig 的字体家族名清单（Linux/部分 mac）；没有 fc-list 就返回空串。"""
    if "families" not in _FONT_CACHE:
        text = ""
        if shutil.which("fc-list"):
            try:
                result = subprocess.run(["fc-list", ":", "family"], capture_output=True,
                                        text=True, encoding="utf-8", errors="replace",
                                        timeout=20)
                text = result.stdout or ""
            except (OSError, subprocess.SubprocessError):
                text = ""
        _FONT_CACHE["families"] = text
    return _FONT_CACHE["families"]


def has_font_family(name):
    """按家族名探测字体是否可用：先看 fontconfig，再退回常见字体目录。"""
    if not name:
        return False
    families = _fc_families()
    if families and name.lower() in families.lower():
        return True
    # 没有 fontconfig（Windows / 精简镜像）时按文件名粗探，避免漏判。
    return any(path.exists() for path in (
        Path("C:/Windows/Fonts") / (name.replace(" ", "") + ".ttf"),
        Path("/usr/share/fonts/opentype/noto") / (name + ".otf"),
        Path("/System/Library/Fonts") / (name + ".ttc"),
    ))


def cjk_fontset():
    """中文正文字体集。

    Windows 用系统宋体/黑体（与 Word 出稿的国赛论文观感一致），mac 用 Songti；
    Linux 优先思源（Noto CJK）——ctex 的 windows/mac/fandol 字体集都不保证机器上
    装了思源，所以探测到思源时返回 "none"（让 ctex 不预置字体），再由
    `write_cjk_header()` 显式配置思源宋体/黑体，这样 xelatex 才会把完整 ToUnicode
    CMap 内嵌进 PDF，中文可复制、可全文检索；没有思源再退回 fandol。
    """
    if Path("C:/Windows/Fonts/simsun.ttc").exists():
        return "windows"
    if Path("/System/Library/Fonts/Supplemental/Songti.ttc").exists():
        return "mac"
    if has_font_family(NOTO_SERIF):
        return "none"
    return "fandol"


def cjk_header_lines():
    """fontset=none 时要注入的思源字体配置（纯函数，便于测试）。"""
    serif = NOTO_SERIF if has_font_family(NOTO_SERIF) else ""
    sans = NOTO_SANS if has_font_family(NOTO_SANS) else ""
    mono = NOTO_MONO if has_font_family(NOTO_MONO) else ""
    if not serif:
        return []
    sans = sans or serif
    lines = [
        "% 由 paper.py 自动生成：ctex fontset=none，显式配置思源 CJK 字体。",
        "% 目的：让 xelatex 内嵌完整 ToUnicode CMap，PDF 中文可复制、可检索。",
        "\\setCJKmainfont[AutoFakeBold=2.2]{" + serif + "}",
        "\\setCJKsansfont[AutoFakeBold=2.2]{" + sans + "}",
    ]
    if mono:
        lines.append("\\setCJKmonofont{" + mono + "}")
    # layout.tex 用 \songti / \heiti 以及 song/hei 字族（标题、摘要、图表题），
    # fontset=none 下这些都没有预置，必须显式定义，否则标题一编译就报字族未定义。
    lines += [
        "\\setCJKfamilyfont{song}[AutoFakeBold=2.2]{" + serif + "}",
        "\\setCJKfamilyfont{hei}[AutoFakeBold=2.2]{" + sans + "}",
        "\\def\\songti{\\CJKfamily{song}}",
        "\\def\\heiti{\\CJKfamily{hei}}",
        "\\def\\fangsong{\\CJKfamily{song}}",
        "\\def\\kaishu{\\CJKfamily{song}}",
    ]
    return lines


def write_cjk_header(workdir):
    """把思源字体配置写成头文件交给 pandoc -H；无思源时返回 None。"""
    lines = cjk_header_lines()
    if not lines:
        return None
    path = Path(workdir) / "cumcm-cjk-fonts.tex"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


_PANDOC_HELP = {}


def pandoc_highlight_args():
    """高亮开关的写法随 pandoc 版本变：2.x 起 `--syntax-highlighting=none`，
    更老的只有 `--no-highlight`。探测 `pandoc --help` 后择一，避免老版本直接
    报 “unknown option” 让整条编译链断在第一步。"""
    if "args" not in _PANDOC_HELP:
        text = ""
        try:
            result = subprocess.run(["pandoc", "--help"], capture_output=True, text=True,
                                    encoding="utf-8", errors="replace", timeout=30)
            text = (result.stdout or "") + (result.stderr or "")
        except (OSError, subprocess.SubprocessError):
            text = ""
        _PANDOC_HELP["args"] = (["--syntax-highlighting=none"]
                                if "--syntax-highlighting" in text else ["--no-highlight"])
    return list(_PANDOC_HELP["args"])


def detect_toolchain():
    """探测转换、编译与 PDF 校验工具链；每一步都有后备项。"""
    engines = [name for name in ("xelatex", "lualatex") if shutil.which(name)]
    if shutil.which("pymupdf") or _module_present("pymupdf") or _module_present("fitz"):
        backend = "pymupdf"
    elif shutil.which("pdftotext") and shutil.which("pdfinfo"):
        backend = "poppler"
    else:
        backend = None
    return {
        "pandoc": shutil.which("pandoc") is not None,
        "engines": engines,
        "engine": engines[0] if engines else None,
        # CUMCM_FORCE_NO_CTEX=1 用于演练“没有 ctex”的兜底链路（回归测试也用它）。
        "ctex": False if os.environ.get("CUMCM_FORCE_NO_CTEX") else has_class("ctexart.cls"),
        "pdf_backend": backend,
    }


def _module_present(name):
    try:
        __import__(name)
        return True
    except ImportError:
        return False


def has_class(name):
    if not shutil.which("kpsewhich"):
        # 没有 kpsewhich 时按引擎判断：xelatex 一般意味着完整 TeX Live，ctex 多半在。
        return shutil.which("xelatex") is not None
    result = subprocess.run(["kpsewhich", name], capture_output=True, text=True)
    return bool(result.stdout.strip())


def run(command, workdir, timeout=600):
    result = subprocess.run(command, cwd=workdir, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=timeout)
    if result.returncode:
        message = result.stdout.decode("utf-8", errors="replace")
        raise ValueError(f"{command[0]} failed:\n{message[-4500:]}")


# ---------------------------------------------------------------- PDF 校验

def _pdfinfo(pdf):
    output = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True,
                            encoding="utf-8", errors="replace").stdout
    info = {}
    for line in output.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            info[key.strip().lower()] = value.strip()
    return info


def _pdftotext(pdf, page=None, bbox=False):
    command = ["pdftotext", "-enc", "UTF-8"]
    if page:
        command += ["-f", str(page), "-l", str(page)]
    command += ["-bbox-layout" if bbox else "-layout", str(pdf), "-"]
    return subprocess.run(command, capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout


def _poppler_page_text(pdf, page):
    return _pdftotext(pdf, page)


def _poppler_cover_lines(pdf):
    """首页按行取文本与纵向位置，用 -bbox-layout 的 XHTML 解析。"""
    xml = _pdftotext(pdf, 1, bbox=True)
    lines = []
    for match in re.finditer(r'<line[^>]*yMin="([\d.]+)"[^>]*yMax="([\d.]+)"[^>]*>(.*?)</line>',
                             xml, re.S):
        words = re.findall(r"<word[^>]*>(.*?)</word>", match.group(3), re.S)
        text = "".join(words).strip()
        if text:
            lines.append((float(match.group(1)), float(match.group(2)), text))
    lines.sort()
    return lines


def pdf_structure(pdf, aux, latex, backend):
    """页数、A4、页脚编号、首页三段间距与摘要填充率。"""
    pages = {}
    for section, page in re.findall(r"\\newlabel\{cumcm-(body|appendix)\}\{\{[^}]*\}\{(\d+)\}", aux):
        pages[section] = int(page)
    if pages.keys() != {"body", "appendix"}:
        raise ValueError("Could not determine body and appendix page boundaries")

    if backend == "pymupdf":
        import pymupdf

        with pymupdf.open(pdf) as reader:
            count = len(reader)
            if not 1 < pages["body"] < pages["appendix"] <= count:
                raise ValueError("Expected a nonempty abstract, body and appendix")
            author = reader.metadata.get("author") or ""
            a4 = all(abs(page.mediabox.width - 595.28) < 2 and
                     abs(page.mediabox.height - 841.89) < 2 for page in reader)
            footers = [page.get_text(sort=True) for page in reader]
            page_one = reader[0].get_text()
            page_two = reader[1].get_text() if count > 1 else ""
            cover = []
            for block in reader[0].get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    text = "".join(span["text"] for span in line["spans"]).strip()
                    if text and not text.isdigit():
                        cover.append((line["bbox"][1], line["bbox"][3], text))
            cover.sort()
    elif backend == "poppler":
        info = _pdfinfo(pdf)
        count = int(re.search(r"\d+", info.get("pages", "0")).group())
        if not 1 < pages["body"] < pages["appendix"] <= count:
            raise ValueError("Expected a nonempty abstract, body and appendix")
        author = info.get("author", "")
        size = re.findall(r"[\d.]+", info.get("page size", ""))
        a4 = len(size) >= 2 and abs(float(size[0]) - 595.28) < 2 and abs(float(size[1]) - 841.89) < 2
        footers = [_poppler_page_text(pdf, number) for number in range(1, count + 1)]
        page_one = footers[0]
        page_two = footers[1] if count > 1 else ""
        cover = [line for line in _poppler_cover_lines(pdf) if not line[2].isdigit()]
    else:
        raise ValueError("没有可用的 PDF 校验后端：请安装 PyMuPDF，或 poppler-utils")

    def page_number(index, page_text):
        """首页不编页码；第 2 页起显示 k-1，正文与页脚编号对齐。"""
        lines = [line.strip() for line in page_text.strip().splitlines() if line.strip()]
        last = lines[-1] if lines else ""
        if index == 1:
            return not last.isdigit()
        return last.isdigit() and int(last) == index - 1

    footer_numbered = all(page_number(index, text) for index, text in enumerate(footers, 1))
    second_page = [line.strip() for line in page_two.strip().splitlines() if line.strip()]
    body_heading_ok = bool(second_page) and second_page[0].startswith("一、")
    gaps, fill = None, None
    if len(cover) >= 3:
        head = [line for line in cover[:5] if "摘" in line[2] or "要" in line[2]]
        if head:
            head_y = min(line[0] for line in head)
            body = [line for line in cover if line[0] > head_y + 10]
            if body:
                gaps = (round(head_y - cover[0][0], 1), round(body[0][0] - head_y, 1))
                fill = round((max(line[1] for line in cover if line[1] < 780) - 70.87) / 700.0, 3)
    # 摘要"占满首页"是正式论文的要求（正文 8 页以上）。4–6 页的示例/短稿没有这个体量，
    # 只给提示，不判失败，否则 examples 里的最小样例永远过不了。
    long_paper = count >= 8
    # 换 Agent 执行时最常见的四类“看起来成功”的硬伤，全部升级成硬检查：
    # 首页页码/页眉、目录页、AI 声明缺位、文献零引用、图表题冒号、附录被表格顶开。
    page_one_lines = [line.strip() for line in page_one.splitlines() if line.strip()]
    # 页码只会出现在页眉/页脚，也就是整页文本的首行或末行；正文里的孤立数字不算。
    cover_standalone_numbers = [line for line in page_one_lines[:1] + page_one_lines[-1:]
                                if re.fullmatch(r"\d{1,3}", line)]
    toc_pages = [index for index, text in enumerate(footers, 1)
                 if re.search(r"(?m)^\s*目\s*录\s*$", text)]
    caption_colon = [match.group(0) for match in
                     re.finditer(r"(图|表)\s*\d+\s*[:：]", latex)]
    caption_colon += [match.group(0) for match in
                      re.finditer(r"(?m)^\s*(图|表)\s*\d+\s*[:：]", "\n".join(footers))]
    ref_head = re.search(r"\\section\*?\{\s*参\s*考\s*文\s*献\s*\}", latex)
    ref_block = latex[ref_head.end():] if ref_head else ""
    refs_present = bool(re.search(r"\\bibitem|\\begin\{cumcmrefs\}|\\begin\{thebibliography\}",
                                  latex)) or bool(
        re.search(r"(?m)^\s*\[(\d{1,3})\]\s+\S|\\item\s*\[\s*\{?\[(\d+)\]", ref_block))
    doc_start = latex.find("\\begin{document}")
    body_start = doc_start if doc_start >= 0 else 0
    body_end = ref_head.start() if ref_head and ref_head.start() > body_start else len(latex)
    # 导言区注释里就有 “[1] 左对齐” 这类字样，统计引用必须先切出正文并去掉注释。
    body_tex = re.sub(r"(?m)(?<!\\)%.*$", "", latex[body_start:body_end])
    # pandoc 会把方括号引用转义成 {[}1{]}，统计前先还原，否则“引用过”会被判成 0。
    body_tex = body_tex.replace("{[}", "[").replace("{]}", "]")
    body_citations = len(re.findall(r"\\cite(?:p|t)?\*?(?:\[[^\]]*\])?\{", body_tex))
    body_citations += len(set(re.findall(r"(?<![!0-9])\[(\d{1,3})\](?!\()", body_tex)))
    # 声明必须是独立章（\section*{AI 工具使用声明}），导言区注释里提到这几个字不算。
    ai_pos = re.search(r"\\section\*?\{\s*(?:AI|ai)[^}]{0,12}(?:声明|说明|记录)", latex)
    # 声明必须在“参考文献”章标题之前；只认章标题，不认正文里提到的“参考文献”四个字。
    ai_declared = bool(ai_pos) and (not ref_head or ai_pos.start() < ref_head.start())
    appendix_page = footers[pages["appendix"] - 1] if pages["appendix"] <= count else ""
    # 去掉页脚页码后再看首行：附录首页第一行必须是“附录”标题。
    appendix_lines = [line.strip() for line in appendix_page.splitlines()
                      if line.strip() and not re.fullmatch(r"\d{1,3}", line.strip())]
    appendix_first = appendix_lines[0] if appendix_lines else ""
    checks = {
        "abstract_one_page": pages["body"] == 2,
        "abstract_keywords_on_page_one": "关键词" in page_one and "关键词" not in page_two,
        # 第 2 页必须直接从“一、问题重述”开始：摘要没有偷跑到正文页，也没有多余空页。
        "body_starts_with_section": body_heading_ok,
        # 正文（不含摘要与附录）硬上限 20 页。
        "body_at_most_20_pages": pages["appendix"] - pages["body"] <= 20,
        "a4": a4,
        "within_20_megabytes": Path(pdf).stat().st_size <= 20_000_000,
        "empty_pdf_author": not author.strip(),
        "no_generated_toc": (r"\tableofcontents" not in latex) and not toc_pages,
        "continuous_footer_numbers": footer_numbered,
        # 首页不许出现独立成行的页码（页眉由 layout.tex 统一关掉）。
        "no_page_number_on_cover": not cover_standalone_numbers,
        # 用了 AI 就必须有声明，且声明必须在参考文献之前。
        "has_ai_declaration": ai_declared,
        # 有文献列表就必须在正文真引用过，杜绝“孤立文献凑数”。
        "bibliography_cited_in_body": (not refs_present) or body_citations > 0,
        # 图表题不许带冒号（“图 1：xxx” 是最常见的版式硬伤）。
        "no_colon_in_captions": not caption_colon,
        # 附录首页第一行必须是“附录”标题：表格漂到标题上方等于整章空置。
        "no_float_before_appendix": appendix_first.startswith("附录"),
        # 直通 tex 手写 [htbp]/[t]/[b] 会被强制改成 [H]；这条保证没有漏网的浮动体。
        "float_placement_H": not re.search(r"\\begin\{table\}\[(?!H\])", latex),
        # 首页：题目→“摘 要”、摘要→首行各留 1 行（1\baselineskip，实测顶端差约 30/32pt），
        # 窗口按 26–40pt 卡住“贴太紧”和“空一大块”两种走形。
        "abstract_heading_tight": bool(gaps) and 26 <= gaps[0] <= 40 and 26 <= gaps[1] <= 40,
        # 只卡下限：留白过多要补内容。贴底（>0.95）不判失败，但会在 warnings 里提示余量不足。
        "abstract_fills_page": fill is not None and (fill >= 0.80 or not long_paper),
    }
    return dict(pages=count, body_starts=pages["body"], appendix_starts=pages["appendix"],
                cover_gaps=gaps, cover_fill=fill, short_paper=not long_paper,
                hard_hits={"cover_numbers": cover_standalone_numbers[:3],
                           "toc_pages": toc_pages,
                           "caption_colon": caption_colon[:5],
                           "citations": body_citations,
                           "references": refs_present},
                checks=checks)


def layout_warnings(tex_text, abstract):
    """版式静态审计：不判失败，但会把违反版式规范的位置逐条列出来。"""
    warnings = []
    specs = re.findall(r"\\begin\{longtable\}\[\]\{@\{\\hspace\{1\.2em\}"
                       r"\\extracolsep\{\\fill\}\}([lcr]+)@\{\\hspace\{1\.2em\}\}", tex_text)
    specs += re.findall(r"\\begin\{tabularx\}\{[^}]*\}\{([^}]*)\}", tex_text)
    for spec in specs:
        if spec.count("c") >= 5:
            warnings.append({"type": "table_many_c_columns", "columns": spec,
                             "note": "请在成品 PDF 核对宽表的对齐、换行和首列宽度。"
                                     "文字受挤压时再缩短或分行表头，必要时分配列宽。"})
            break
    stray = [number for number, line in enumerate(tex_text.splitlines(), 1)
             if "\\noindent" in line and "关键词" not in line]
    if stray:
        warnings.append({"type": "noindent_misuse", "lines": stray[:8],
                         "note": "除关键词行外不要用 \\noindent：正文与公式后的段落必须保留两字符首行缩进。"})
    for block in re.findall(r"\\section\{[^}]*符号说明[^}]*\}(.*?)(?=\\section\{|\\clearpage)",
                            tex_text, re.S):
        for row in re.findall(r"^([^\n]*&[^\n]*)\\\\\s*$", block, re.M):
            cells = row.split("&")
            if len(cells) >= 2:
                # 新版符号表是 3 列（符号 | 意义 | 备注/单位），符号在第 1 列；
                # 老版 4 列（序号 | 符号 | 含义 | 单位）符号在第 2 列，两种都要兼容。
                symbol = cells[0] if len(cells) == 3 else cells[1]
                # 一行两个符号：要么两个 $...$，要么两个 \(...\)，或逗号分隔的数学项。
                pairs = symbol.count("$") // 2 + symbol.count("\\(")
                if pairs >= 2:
                    warnings.append({"type": "symbol_row_packed", "row": row.strip()[:60],
                                     "note": "符号表一行只写一个符号：宁可表格长两行，"
                                             "也不要把两个符号堆在一起。"})
                    break
    if abstract and "针对问题" not in abstract:
        warnings.append({"type": "abstract_question_lead",
                         "note": "摘要每问用加粗的“针对问题一，”开头（连“针对”一起加粗，中文逗号衔接），"
                                 "每问 3–5 行、只留模型+方法+绑定数字；核心模型名与主结论数字适度加粗。"})
    # 小问编号硬规则：一律中文数字 + 中文逗号（“针对问题一，”），不写“针对问题 1，”。
    arabic_lead = re.findall(r"针对问题\s*[0-9０-９]+", abstract or "")
    if arabic_lead:
        warnings.append({"type": "abstract_question_numbering", "examples": arabic_lead[:4],
                         "note": "摘要小问编号必须用中文数字：“针对问题一，”“针对问题二，”，"
                                 "严禁“针对问题 1，/ 针对问题 2，”这种阿拉伯数字写法。"})
    for block in re.findall(r"\\section\{[^}]*模型(?:的)?评价[^}]*\}(.*?)"
                            r"(?=\\section\*?\{|\\clearpage|\\end\{document\})",
                            tex_text, re.S):
        items = len(re.findall(r"[（(]\s*\d+\s*[）)]", block))
        if items < 6:
            warnings.append({"type": "evaluation_not_itemized", "items": items,
                             "note": "模型评价与改进必须分条：优点 / 缺点 / 改进与展望三节，"
                                     "每条以“（1）”起头独立成段，不要写成大段散文。"})
        break
    # 问题分析逐问引导词：只认“问题一：核心主题短语”+ 1 个全角空格，旧写法一律点名。
    for block in re.findall(r"\\section\{[^}]*问题分析[^}]*\}(.*?)"
                            r"(?=\\section\*?\{|\\clearpage|\\end\{document\})",
                            tex_text, re.S):
        legacy = re.findall(r"对于问题\s*[0-9０-９一二三四五六七八九十]+[，,、]"
                            r"|^[（(]\s*[1-9]\s*[）)]"
                            r"|\\textbf\{[（(]\s*[1-9]\s*[）)]"
                            r"|问题\s*[0-9０-９]+\s*[：:]", block, re.M)
        if legacy:
            warnings.append({"type": "analysis_question_numbering", "examples": legacy[:4],
                             "note": "问题分析逐问段落段首只写“问题一：核心主题短语”（中文数字 + 中文冒号），"
                                     "严禁“对于问题 1，”“（1）”“问题 1：”。"})
        # 中文数字开头但没跟中文冒号：多半是把“问题重述”的写法搬到了问题分析。
        uncolonized = re.findall(r"\\textbf\{问题([一二三四五六七八九十]+)(?!：)", block)
        uncolonized += re.findall(r"\{\\heiti\\bfseries 问题([一二三四五六七八九十]+)(?!：)", block)
        if uncolonized:
            warnings.append({"type": "analysis_question_lead_format", "examples": uncolonized[:4],
                             "note": "问题分析引导词要写足“问题一：核心主题短语”（8–14 字主题短语 + 全角空格），"
                                     "不能只有“问题一”，也不要和问题重述的“问题一　正文”混用。"})
        # 引导词收尾必须直接跟全角空格，补冒号/逗号/句点都会让首句读成半截。
        tails = set(re.findall(r"\{\\heiti\\bfseries 问题[一二三四五六七八九十]+：[^{}]*\}(.)", block))
        if tails - {"\u3000", ""}:
            warnings.append({"type": "analysis_lead_punctuation", "chars": sorted(tails)[:4],
                             "note": "问题分析引导词末尾不加任何标点，只空 1 个全角空格（U+3000）再写分析正文。"})
    # 模型假设：不用 1./（1）列表，主句“假设一：……”必须加粗且句末带句号。
    for block in re.findall(r"\\section\{[^}]*模型假设[^}]*\}(.*?)"
                            r"(?=\\section\*?\{|\\clearpage|\\end\{document\})",
                            tex_text, re.S):
        listed = re.findall(r"^\s*(?:\d+[.、)]|[（(]\s*\d+\s*[）)])", block, re.M)
        if listed:
            warnings.append({"type": "assumption_list_numbering", "examples": listed[:6],
                             "note": "模型假设不用 1./（1）列表：每条写成“**假设一：核心假设一句话概括。**”"
                                     "独占一段，依据换行另起一段。"})
        plain_leads = re.findall(r"^[ \t]*(?!\\textbf\{)(?!\\heiti\\bfseries )假设[一二三四五六七八九十]+[：:]",
                                 block, re.M)
        if plain_leads:
            warnings.append({"type": "assumption_lead_not_bold", "examples": plain_leads[:4],
                             "note": "每条假设的主句要整句加粗：“**假设一：……。**”，依据段不加粗。"})
        bold_leads = re.findall(r"\\textbf\{假设[一二三四五六七八九十]+[：:][^{}]*\}", block)
        unpunctuated = [item for item in bold_leads if not item[:-1].endswith("。")]
        if unpunctuated:
            warnings.append({"type": "assumption_lead_period", "examples": unpunctuated[:3],
                             "note": "假设主句以中文句号收尾：“**假设一：核心假设一句话概括。**”，"
                                     "句号在加粗范围内。"})
    return warnings


def review_warnings(text, abstract):
    """不判失败的提示：摘要手写数字、贴底排版、空话短语。

    abstract 必须是**展开前的原稿**（claim 还是 {{claim:...}} 标记），
    这样扫出来的小数/百分比才是真正手写、没走绑定的数字。
    """
    warnings = []
    handwritten = handwritten_numbers(abstract)
    if handwritten:
        warnings.append({"type": "abstract_handwritten_number",
                         "examples": [hit["value"] for hit in handwritten[:8]],
                         "note": "摘要中的结果数值/百分比疑似手写，关键结果应改为 {{claim:id}} 绑定"
                                 "（年份、图表编号、常数与题给设定已自动排除）。"})
    phrases = [word for word in EMPTY_PHRASES if word in text]
    if phrases:
        warnings.append({"type": "empty_phrase", "examples": phrases,
                         "note": "空话短语没有信息量；改成可核对的数值或删掉。"})
    return warnings


def project_dependencies(recorder, project, temporary):
    files = set()
    if not recorder.is_file():
        return {}
    for line in recorder.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("INPUT "):
            path = (project / line[6:]).resolve()
            if path.is_relative_to(project) and not path.is_relative_to(temporary) and path.is_file():
                files.add(path)
    return {path.relative_to(project).as_posix(): digest(path) for path in sorted(files)}


def consistency_inputs(source):
    """项目级静态检查输入；不存在就跳过，老项目无需补建 glossary。"""
    result = {}
    for name in ("glossary.json", "symbols.md", "assumptions.md"):
        path = source.parent / name
        if path.is_file():
            result[name] = path
    # express 没有独立 symbols/assumptions 文件时，model_plan.md 是符号与假设的
    # 兜底来源：纳入指纹，plan 一改 --check 就要求重编译重检查，不许空跑。
    if not {"symbols.md", "assumptions.md"} <= result.keys():
        plan = source.parent / "model_plan.md"
        if plan.is_file():
            result["model_plan.md"] = plan
    return result


def extract_section(text, keyword):
    """按标题关键词切出一节内容（到下一个同级或更高级标题为止）。"""
    headings = list(re.finditer(r"^(#{1,6})[ \t]+(.+?)[ \t]*$", text or "", re.M))
    for index, match in enumerate(headings):
        if keyword not in match.group(2):
            continue
        level = len(match.group(1))
        end = next((item.start() for item in headings[index + 1:]
                    if len(item.group(1)) <= level), len(text))
        return text[match.end():end]
    return None


def consistency_findings(raw, mode, tex_text, inputs):
    if consistency_check is None:
        return []
    symbols_text = assumptions_text = None
    if inputs.get("symbols.md") is None or inputs.get("assumptions.md") is None:
        # 兜底顺序：model_plan.md → paper.md 对应章节；找不到才跳过该项。
        plan = inputs.get("model_plan.md")
        candidates = ([plan.read_text(encoding="utf-8-sig")] if plan else []) + [raw or ""]
        if inputs.get("symbols.md") is None:
            symbols_text = next((section for section in
                                 (extract_section(text, "符号") for text in candidates)
                                 if section), None)
        if inputs.get("assumptions.md") is None:
            assumptions_text = next((section for section in
                                     (extract_section(text, "假设") for text in candidates)
                                     if section), None)
    return consistency_check.check(
        raw if mode == "md" else None, tex_text,
        glossary=inputs.get("glossary.json"), symbols=inputs.get("symbols.md"),
        assumptions=inputs.get("assumptions.md"),
        symbols_text=symbols_text, assumptions_text=assumptions_text)


# ---------------------------------------------------------------- 编译主流程

def annotate_tex(tex_text):
    """对转出的 tex 做版式后处理：摘要标题、关键词、标题编号、三线表、页码起点。"""
    # 图注 \caption{图 1 …} 里手写的“图 1”前缀与自动编号重复，剥掉只留标题文字。
    tex_text = re.sub(r"\\caption\{(?:图|表)\s*\d+\s*[：:]?\s*", r"\\caption{", tex_text)
    tex_text = re.sub(r"\\section\{\s*摘\s*要\s*\}(\\label\{[^}]*\})?", r"\\cumcmabstract",
                      tex_text, count=1)
    # 首页不编页码、正文从 1 起：page 计数器在正文处重置，但 aux 里仍记物理页号，
    # 这样“摘要是否单独一页”“正文是否超页”这类判断不受编号偏移影响。
    if r"\cumcmPageMark" not in tex_text:
        tex_text = tex_text.replace(
            r"\begin{document}",
            "\\makeatletter\n"
            "\\newcommand{\\cumcmPageMark}[1]{\\immediate\\write\\@auxout{\\string\\newlabel{#1}"
            "{{\\the\\numexpr\\value{page}\\relax}{\\the\\numexpr\\value{page}\\relax}}}}\n"
            "\\makeatother\n\\begin{document}", 1)
    # pandoc 会把连写的 \clearpage\label{...} 拆成两行，替换必须容忍中间空白。
    body_mark = re.compile(r"\\clearpage\s*\\label\{cumcm-body\}")
    appendix_mark = re.compile(r"\\clearpage\s*\\label\{cumcm-appendix\}")
    if r"\cumcmabstract" in tex_text:
        tex_text = body_mark.sub(
            "\\\\par\\\\endgroup\n\\\\clearpage\\\\pagestyle{plain}"
            "\\\\cumcmPageMark{cumcm-body}", tex_text, count=1)
    tex_text = appendix_mark.sub(
        "\\\\clearpage\\\\cumcmAppendixNumbering\\\\cumcmPageMark{cumcm-appendix}",
        tex_text, count=1)
    tex_text = normalize_headings(tex_text)
    # 问题分析逐问引导词“问题一：核心主题短语”整段走黑体加粗：\textbf 是宋体加粗，
    # 这里换字族到 \heiti（两份 layout 都提供该命令），保证引导词与正文明显分层。
    tex_text = re.sub(r"\\textbf\{(问题[一二三四五六七八九十0-9]+：[^{}]*)\}",
                      r"{\\heiti\\bfseries \1}", tex_text)
    # AI 工具使用声明 / 参考文献 / 附录：无编号章（\section*），不占正文一级章号。
    tex_text = re.sub(
        r"\\section\{(参考文献|AI\s*工具使用(?:声明|说明|详情)|附录[^{}]*)\}"
        r"(?:\\label\{[^}]*\})?",
        r"\\section*{\1}", tex_text)
    # 附录子节编号由 \cumcmAppendixNumbering 自动生成（附录 A / 附录 B）：
    # 标题里手写的“附录A”前缀剥掉，避免“附录 A 附录A 核心代码”式重复。
    app_pos = tex_text.find("\\cumcmAppendixNumbering")
    if app_pos >= 0:
        tail = tex_text[app_pos:]
        tail = re.sub(r"\\(subsection|subsubsection)\{\s*附录\s*[A-Z一二三四五六七八九十]+"
                      r"\s*[　.、：:]?\s*", r"\\\1{", tail)
        tex_text = tex_text[:app_pos] + tail
    tex_text = normalize_keywords(tex_text)
    # 表格一律锁死原位：符号表等不允许漂到下一页，只在本章留一句“见表”。
    tex_text = re.sub(r"\\begin\{table\}(?:\[[^\]]*\])?", r"\\begin{table}[H]", tex_text)
    ref_pos = tex_text.find(r"\section*{参考文献}")
    if ref_pos >= 0:
        # 在章标题默认的 9pt 段前留白之外补 7pt，并抵消段距。
        tex_text = tex_text.replace(
            r"\section*{参考文献}",
            "\\vspace{\\dimexpr 7pt-\\parskip\\relax}\\section*{参考文献}", 1)
        tex_text = format_references(tex_text)

    # pandoc 会在每张表前插 \needspace{5.2cm} 防止表被劈开，但实测它会把
    # 明明放得下的符号表整块顶到下一页，留下大半页空白（国奖稿不允许）。
    # longtable 自带 \endhead 会续排表头，撕开也比留白页好看，故整段删掉。
    tex_text = re.sub(r"\\needspace\{[^}]*\}", "", tex_text)
    # 在符号章标题前给引导语、表题、表头和首行预留位置，长表仍可续页。
    tex_text = tex_text.replace(
        r"\section{符号说明}",
        "\\ifdefined\\Needspace\\Needspace{8\\baselineskip}\\fi\n\\section{符号说明}", 1)
    # 三线表：横线顶满版心，但首列左侧与末列右侧留对称 1.2em 内边距，
    # 文字不贴横线两端；\extracolsep{\fill} 把中间列拉开撑满版心。
    tex_text = tex_text.replace(
        r"\begin{longtable}[]{@{}",
        r"\begin{longtable}[]{@{\hspace{1.2em}\extracolsep{\fill}}")
    spec = re.compile(r"\\begin\{longtable\}\[\]\{@\{\\hspace\{1\.2em\}"
                      r"\\extracolsep\{\\fill\}\}([lcr]+)@\{\}\}")

    def center_columns(match):
        # 表内默认居中（国赛观感）；但源稿写了混合对齐（如符号表 |:---:|:---|:---:|）
        # 就是作者明确要对齐，照搬 l/c/r，别把“符号意义”列也强行居中。
        spec_text = match.group(1)
        columns = spec_text if len(set(spec_text)) > 1 else "c" * len(spec_text)
        return ("\\begin{longtable}[]{@{\\hspace{1.2em}\\extracolsep{\\fill}}" +
                columns + "@{\\hspace{1.2em}}}")

    return continued_footer(dualize_key_value_tables(
        spec.sub(center_columns, tex_text)))


# 两列键值表：单格超过这个字数就当成“说明型长文本表”，不做左右对排。
DUAL_TABLE_MAX_CELL = 24
DUAL_TABLE = re.compile(
    r"\\begin\{longtable\}\[\]\{@\{\\hspace\{1\.2em\}\\extracolsep\{\\fill\}\}"
    r"cc@\{\\hspace\{1\.2em\}\}\}(.*?)\\end\{longtable\}", re.S)


def dual_cell_weight(cell):
    """单元格“可见字数”：去掉 \\textasciitilde 一类命令与花括号后按字符计。"""
    text = re.sub(r"\\[a-zA-Z]+\s*", "~", cell)
    return len(text.replace("{", "").replace("}", ""))


def dualize_key_value_tables(tex_text):
    """两列键值表改成左右并排对偶表，中间一行双竖线分隔。

    一行只有“参数 | 取值”两条时，铺满版心会中间空一大片；拆成左右两组键值
    （左半在前、右半在后），中间用 `||` 双竖线分隔，版心填满且一屏多装一倍参数。
    只处理 ≥4 行、每行恰好两格、单格 ≤24 字的两列表；表头两格复制成四格，
    行数为奇数时右半最后补空格。
    """

    def convert(match):
        body = match.group(1)
        lines = body.split("\n")
        header_index, data_positions = None, []
        # pandoc 的表结构：\endhead 之后紧跟 \bottomrule…\endlastfoot 页脚块，
        # 数据行从 \endlastfoot 之后才开始，逐行扫描要跳过这段控制行。
        state, saw_head, saw_foot = "pre", False, False
        for index, line in enumerate(lines):
            text = line.strip()
            if not text:
                continue
            if text.startswith("\\endhead"):
                state, saw_head = "foot", True
                continue
            if text.startswith("\\endlastfoot"):
                state, saw_foot = "data", True
                continue
            if text.startswith(("\\toprule", "\\midrule", "\\bottomrule",
                                "\\caption", "\\label")):
                continue
            if state == "pre":
                if header_index is None and "&" in text:
                    header_index = index
            elif state == "data":
                data_positions.append(index)
        rows = [lines[index].strip() for index in data_positions]
        if not (saw_head and saw_foot) or len(rows) < 4 or header_index is None:
            return match.group(0)
        cells = []
        for row in rows:
            if row.count("&") != 1 or not row.endswith("\\\\"):
                return match.group(0)
            left, right = (part.strip() for part in row[:-2].split("&"))
            if "\\&" in row or dual_cell_weight(left) > DUAL_TABLE_MAX_CELL \
                    or dual_cell_weight(right) > DUAL_TABLE_MAX_CELL:
                return match.group(0)
            cells.append((left, right))
        header = lines[header_index].strip()
        labels = [part.strip() for part in header[:-2].split("&")]
        if len(labels) != 2 or not header.endswith("\\\\"):
            return match.group(0)
        half = (len(cells) + 1) // 2
        merged = []
        for k in range(half):
            left = " & ".join(cells[k])
            right = (" & ".join(cells[k + half]) if k + half < len(cells)
                     else "\\hspace*{0pt} & ")
            merged.append("%s & %s \\\\" % (left, right))
        replaced = {header_index: " & ".join(labels * 2) + " \\\\"}
        replaced.update({data_positions[k]: merged[k] for k in range(half)})
        dropped = set(data_positions[half:])
        new_lines = [replaced.get(index, line)
                     for index, line in enumerate(lines) if index not in dropped]
        return ("\\begin{longtable}[]{@{\\hspace{1.2em}\\extracolsep{\\fill}}"
                "cc||cc@{\\hspace{1.2em}}}" + "\n".join(new_lines) + "\\end{longtable}")

    return DUAL_TABLE.sub(convert, tex_text)


def continued_footer(tex_text):
    """跨页三线表：非末页底线下方右对齐五号“续下页”，末页只画底线。

    下一页的 \\endhead 保留顶线 + 重复表头 + 中线（pandoc 已提供）。
    """
    spec = re.compile(r"\\begin\{longtable\}\[\]\{@\{\\hspace\{1\.2em\}"
                      r"\\extracolsep\{\\fill\}\}([lcr|]+)@\{\\hspace\{1\.2em\}\}\}")
    pattern = re.compile(r"\\bottomrule\\noalign\{\}(\s*)\\endlastfoot")

    def add_footer(match):
        table = match.group()
        standard = spec.match(table)
        if standard:
            columns = len(re.findall(r"[lcr]", standard[1]))
        else:
            # Pandoc 对较长的索引表写出带 \arraybackslash 的固定宽度 p 列。
            declaration = table.partition(r"\toprule")[0]
            columns = len(re.findall(r"\\arraybackslash\}p\{", declaration))
        if not columns:
            return table

        def continued(footer):
            ws = footer[1]
            return ("\\bottomrule\\noalign{}" + ws +
                    f"\\multicolumn{{{columns}}}{{r}}{{\\small 续下页}}\\\\\n"
                    "\\endfoot\n\\bottomrule\\noalign{}" + ws + "\\endlastfoot")

        return pattern.sub(continued, table, count=1)

    return TABLE.sub(add_footer, tex_text)


def format_references(tex_text):
    """参考文献：五号字、1.28 倍行距、6pt 条间距、严格悬挂缩进（cumcmrefs 环境）。

    编号 [1] 左对齐版心左侧，续行与第一行内容左端齐平，编号与内容间 0.8em。
    tex 直通模式手写的 thebibliography 保持原样，不强行转换。
    """
    # 这里的注入量与 annotate_tex 必须逐字一致（净 16pt = 6pt 段前 + 10pt 补白 − parskip），
    # 否则 format_references 找不到锚点会静默跳过，参考文献退回 pandoc 裸文本。
    head = "\\vspace{\\dimexpr 10pt-\\parskip\\relax}\\section*{参考文献}"
    pos = tex_text.find(head)
    if pos < 0:
        return tex_text
    start = pos + len(head)
    app = tex_text.find("\\clearpage\\cumcmAppendixNumbering", start)
    end = app if app >= 0 else tex_text.find("\\end{document}", start)
    if end < 0:
        return tex_text
    body = tex_text[start:end]
    # 直通 tex 模式可能已经手写了 cumcmrefs / list：再包一层会触发
    # “Something's wrong--perhaps a missing \item”，见到任何既有列表环境就原样放过。
    if any(tok in body for tok in ("\\bibitem", "\\begin{thebibliography}",
                                   "\\begin{cumcmrefs}", "\\begin{list}")):
        return tex_text
    body = body.replace("\\begingroup\\small", "").replace("\\endgroup", "")
    # pandoc 把方括号转义成 {[}1{]}；两种写法都认。条目无论空行分隔还是连写，
    # 一律按行首编号切成独立条目。
    label = r"(?:\[(\d+)\]|\{\[\}(\d+)\{\]\})"
    body = re.sub(r"(?m)^(?=(?:\[\d+\]|\{\[\}\d+\{\]\}))", "\n", body)
    items = []
    for para in re.split(r"\n\s*\n", body.strip()):
        para = para.strip()
        if not para:
            continue
        match = re.match(label + r"\s*", para)
        if match:
            number = match.group(1) or match.group(2)
            items.append("\\item[{[%s]}] %s" % (number, para[match.end():]))
        else:
            items.append(para)
    if not items:
        return tex_text
    block = "\n\\begin{cumcmrefs}\n" + "\n".join(items) + "\n\\end{cumcmrefs}\n"
    return tex_text[:start] + block + tex_text[end:]


# 标题里手写的编号（“一、”“5.1 ”）在自动编号下会重复：统一剥掉，由模板编号。
HEADING_NUMBER = re.compile(r"^\s*(?:[一二三四五六七八九十]+、|\d+(?:\.\d+)*[\.、]?)\s*")


def normalize_headings(tex_text):
    """剥掉各级标题开头手写的编号；同时把 4 级标题降级成缩进的（n）段落。"""

    def section(match):
        title = HEADING_NUMBER.sub("", match.group(2)).strip()
        if match.group(1) == "section":
            title = re.sub(r"^(问题[一二三四五六七八九十\d]+)\s*[：:]\s*", r"\1：", title)
        return f"\\{match.group(1)}{{{title}}}"

    tex_text = re.sub(r"\\(section|subsection|subsubsection)\{([^{}]*)\}", section, tex_text)
    # pandoc 把 #### 映射成 \paragraph：国赛只允许三级标题，降级为（n）引导段落。
    tex_text = re.sub(r"\\paragraph\{([^{}]*)\}", r"\\textbf{\1}。", tex_text)
    return tex_text


LEAD_SECTIONS = {
    "abstract": ("摘要",),
    "restate": ("问题重述", "问题提出"),
    "analysis": ("问题分析",),
}
CN_NUMERALS = "一二三四五六七八九十"
# 小问段首：只在这三节的正文行内规整，绝不全局替换——正文推理与附录里出现的
# “问题一”是普通名词，全局正则会把它们一起改坏。
RESTATE_LEAD = re.compile(
    r"^(?P<pad>[ \t]*)(?P<bold>\*\*)?问题[ \t]*(?P<num>[0-9０-９一二三四五六七八九十]+)"
    r"(?P<close>\*\*)?(?P<gap>[ \t\u3000]*[：:、,，.。]?[ \t\u3000]*)(?P<rest>.*)$")
ANALYSIS_BOLD = re.compile(
    r"^(?P<pad>[ \t]*)\*\*问题[ \t]*(?P<num>[0-9０-９一二三四五六七八九十]+)[ \t]*"
    r"(?P<colon>[：:]?)[ \t]*(?P<topic>[^*]+?)[ \t]*\*\*[ \t\u3000]*(?P<rest>.*)$")
ANALYSIS_PLAIN = re.compile(
    r"^(?P<pad>[ \t]*)问题[ \t]*(?P<num>[0-9０-９一二三四五六七八九十]+)[ \t]*"
    r"[：:][ \t]*(?P<topic>[^，。；;：:\s]{2,20})[ \t\u3000]+(?P<rest>.*)$")
ABSTRACT_LEAD = re.compile(
    r"^(?P<pad>[ \t]*)(?P<bold>\*\*)?针对问题[ \t]*(?P<num>[0-9０-９一二三四五六七八九十]+)"
    r"[ \t]*(?P<punct>[，,：:]?)[ \t]*(?P<close>\*\*)?[ \t\u3000]*(?P<rest>.*)$")


def cn_number(value):
    """把 1–20 的阿拉伯数字换成中文数字；已是中文的原样返回。"""
    if not value.isdigit():
        return value
    number = int(value)
    if 1 <= number <= 10:
        return CN_NUMERALS[number - 1]
    if 11 <= number <= 19:
        return "十" + CN_NUMERALS[number - 11]
    if number == 20:
        return "二十"
    return value


def _abstract_lead(line):
    match = ABSTRACT_LEAD.match(line)
    if not match:
        return None
    number, rest = cn_number(match["num"]), match["rest"].lstrip(" \t\u3000")
    return f"{match['pad']}**针对问题{number}，**{rest}"


def _restate_lead(line):
    match = RESTATE_LEAD.match(line)
    if not match:
        return None
    bolded = bool(match["bold"] and match["close"])
    # “问题一中……”这类正文续写不是列举段，保守起见不动。
    if not bolded and not match["gap"] and match["rest"]:
        return None
    number, rest = cn_number(match["num"]), match["rest"].lstrip(" \t\u3000")
    return f"{match['pad']}**问题{number}**\u3000{rest}"


def _analysis_lead(line):
    bold = ANALYSIS_BOLD.match(line)
    if bold and bold["topic"].strip():
        number = cn_number(bold["num"])
        rest = bold["rest"].lstrip(" \t\u3000")
        return f"{bold['pad']}**问题{number}：{bold['topic'].strip()}**\u3000{rest}"
    plain = ANALYSIS_PLAIN.match(line)
    if plain:
        number = cn_number(plain["num"])
        rest = plain["rest"].lstrip(" \t\u3000")
        return f"{plain['pad']}**问题{number}：{plain['topic'].strip()}**\u3000{rest}"
    return None


def _keyword_line(line):
    """摘要关键词行：标签统一加粗 + 一个全角空格（词间空格在 tex 阶段再归一）。"""
    match = re.match(r"^[ \t]*\*\*关键词\*\*[：:]?[ \t\u3000]*(?P<words>.*)$", line)
    if not match:
        return None
    words = re.sub(r"[ \t\u3000]{2,}", "\u3000\u3000", match["words"].strip())
    return f"**关键词**\u3000{words}" if words else "**关键词**"


LEAD_FIXERS = {"abstract": lambda line: _keyword_line(line) or _abstract_lead(line),
               "restate": _restate_lead, "analysis": _analysis_lead}


def normalize_question_leads(text):
    """按章节作用域规整小问段首，返回 (新文本, 修复记录)。

    只在“摘要 / 问题重述（问题提出）/ 问题分析”三节内动正文行：统一中文数字、
    加粗引导词、一个全角空格衔接；代码围栏与标题行一律跳过。修复记录带源稿行号，
    便于把结果回写源稿而不是每次靠脚本救。
    """
    lines = text.splitlines()
    section, fence, fixes = None, False, []
    for index, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        heading = re.match(r"^#{1,6}[ \t]+(.*)$", line)
        if heading:
            title = heading.group(1)
            section = next((key for key, names in LEAD_SECTIONS.items()
                            if any(name in title for name in names)), None)
            continue
        if section is None or not line.strip():
            continue
        fixed = LEAD_FIXERS[section](line)
        if fixed is None or fixed == line:
            continue
        fixes.append({"line": index + 1, "section": section,
                      "before": line.strip()[:40], "after": fixed.strip()[:40]})
        lines[index] = fixed
    body = "\n".join(lines)
    return body + ("\n" if text.endswith("\n") else ""), fixes


KEYWORDS_LABEL = re.compile(r"(?:\\noindent)?\\textbf\{关键词[：:]?\}[：:]?[\s\u3000]*")


def normalize_keywords(tex_text):
    """关键词行：标签统一成加粗的“关键词：”，词间改两个全角空格，行前留 12pt。"""
    match = KEYWORDS_LABEL.search(tex_text)
    if not match:
        return tex_text
    head = tex_text[:match.start()]
    tail = tex_text[match.end():]
    end = re.search(r"\n\s*\n|\n\s*\\", tail)
    words = tail[:end.start()] if end else tail
    rest = tail[end.start():] if end else ""
    words = re.sub(r"[；;、]", "\u3000\u3000", words)
    words = re.sub(r"[ \t]*\n[ \t]*", "", words)
    words = re.sub(r"[\u3000 ]{2,}", "\u3000\u3000", words).strip(" \u3000")
    # 标签后固定 1 个全角空格、词间固定 2 个全角空格：源稿里多写的空格已被
    # KEYWORDS_LABEL 吞掉，这里不再叠加，杜绝“关键词：”后 3–4 汉字宽的留白。
    label = "\\vspace{12pt}\n\\noindent\\textbf{关键词：}"
    return head + label + ("\u3000" if words else "") + words + rest


def pandoc_to_tex(markdown, tex, workdir, ctex):
    command = ["pandoc", str(markdown), "-s", "-f", "markdown-smart", "-t", "latex",
               "-V", "papersize=a4", "-V", "geometry:margin=2.5cm", "-V", "date="]
    command += pandoc_highlight_args()
    if ctex:
        fontset = cjk_fontset()
        command += ["-V", "documentclass=ctexart", "-V", "classoption=zihao=-4",
                    "-V", "classoption=fontset=" + fontset, "-H", str(LAYOUT)]
        if fontset == "none":
            # 思源模式：ctex 不预置字体，显式配置宋体/黑体，顺带补齐 song/hei 字族。
            header = write_cjk_header(workdir)
            if header is not None:
                command += ["-H", str(header)]
    else:
        command += ["-V", "documentclass=article", "-V", "classoption=12pt",
                    "-V", "lang=zh-CN", "-H", str(LAYOUT_FALLBACK)]
    command += ["-o", str(tex)]
    run(command, workdir)


def compile_paper(source, manifest, out, check, input_format="auto", engine="auto"):
    toolchain = detect_toolchain()
    suffix = source.suffix.lower()
    mode = input_format
    if mode == "auto":
        mode = "tex" if suffix == ".tex" else "md"
    if mode == "md" and not toolchain["pandoc"]:
        raise ValueError("缺少 pandoc：改写 paper.tex 并用 --input-format tex 直通编译，"
                         "或先安装 pandoc（见 references/delivery.md）")
    if not toolchain["engine"]:
        raise ValueError("缺少 LaTeX 引擎：需要 xelatex 或 lualatex")
    if not toolchain["pdf_backend"]:
        raise ValueError("缺少 PDF 校验后端：需要 PyMuPDF 或 poppler（pdfinfo/pdftotext）")
    if engine == "auto":
        engine = toolchain["engine"]
    elif engine not in toolchain["engines"]:
        raise ValueError(f"指定的引擎不可用：{engine}")

    raw = source.read_text(encoding="utf-8-sig")
    if mode == "md":
        validate_markdown(raw)
    else:
        validate_markers(raw)
        if r"\begin{document}" not in raw:
            raise ValueError("paper.tex 需要一个完整的 LaTeX 文档（含 \\begin{document}）")
    expanded, bindings = expand_claims(raw, manifest)
    expanded, quote_warnings = normalize_quotes(expanded)
    lead_fixes = []
    if mode == "md":
        expanded, lead_fixes = normalize_question_leads(expanded)
        expanded = style_captions_markdown(expanded)

    names = ("paper.tex", "paper.pdf") if mode == "tex" else ("paper.md", "paper.tex", "paper.pdf")
    files = {name: out / name for name in names}
    report = out / "paper-audit.json"
    if source.resolve() in files.values():
        raise ValueError("Use an output directory separate from the paper source")
    inputs = consistency_inputs(source)
    snapshot = {"claims": bindings, "source_sha256": digest(source),
                "input_format": mode, "engine": engine, "pdf_backend": toolchain["pdf_backend"],
                "consistency_inputs": {name: digest(path) for name, path in inputs.items()}}
    framed_appendix = r"\begin{cumcmAppendixBox}" in raw.split(APPENDIX, 1)[1]
    if framed_appendix:
        snapshot["appendix_layout_sha256"] = digest(APPENDIX_LAYOUT)
    if check:
        previous = read_json(report)
        changed = [key for key, value in snapshot.items() if previous.get(key) != value]
        changed.extend(name for name, path in files.items() if digest(path) != previous["files"][name])
        for name, checksum in previous.get("dependencies", {}).items():
            path = (source.parent / name).resolve()
            if not path.is_relative_to(source.parent) or not path.is_file() or digest(path) != checksum:
                changed.append(name)
        if changed:
            raise ValueError("Paper changed; recompile and review: " + ", ".join(changed))
        warnings = list(previous.get("warnings", []))
        if quality_gate is not None:
            # --check 也跑一遍内容门禁：只提示，不改缓存报告；同类旧告警先剔掉再补新的。
            gate = quality_gate.check(raw if mode == "md" else None,
                                      files["paper.tex"].read_text(encoding="utf-8"))
            warnings = [item for item in warnings if item.get("type") not in quality_gate.GATE_TYPES]
            warnings.extend(gate)
        if consistency_check is not None:
            static = consistency_findings(raw, mode,
                                          files["paper.tex"].read_text(encoding="utf-8"), inputs)
            warnings = [item for item in warnings if item.get("type") not in consistency_check.CHECK_TYPES]
            warnings.extend(static)
            checks = dict(previous.get("checks", {}),
                          consistency_ok=not any(item.get("severity") == "error" for item in static))
            previous = dict(previous, checks=checks)
        return dict(previous, warnings=warnings)

    raw_abstract = raw.split(BODY)[0]
    annotated = expanded.replace(BODY, r"\clearpage\label{cumcm-body}")
    annotated = annotated.replace(APPENDIX, r"\clearpage\label{cumcm-appendix}")

    with TemporaryDirectory(prefix="cumcm-paper-", dir=source.parent) as temp:
        folder = Path(temp)
        markdown, tex = folder / "paper.md", folder / "paper.tex"
        if mode == "md":
            markdown.write_text(annotated, encoding="utf-8")
            pandoc_to_tex(markdown, tex, source.parent, toolchain["ctex"])
            tex_text = tex.read_text(encoding="utf-8")
        else:
            tex_text = annotated
        if framed_appendix:
            header = APPENDIX_LAYOUT.read_text(encoding="utf-8")
            tex_text = tex_text.replace(r"\begin{document}", header + "\n" + r"\begin{document}", 1)
        # 直通 tex 里手写的 [htbp]/[t]/[b] 会被下面强制改成 [H]，先把违规位置记下来提醒作者。
        loose_floats = [spec for spec in re.findall(r"\\begin\{table\}\[([^\]]*)\]", tex_text)
                        if "H" not in spec]
        tex.write_text(annotate_tex(tex_text), encoding="utf-8")
        command = [engine, "-no-shell-escape", "-halt-on-error", "-interaction=nonstopmode",
                   "-recorder", "-output-directory=" + folder.name, f"{folder.name}/{tex.name}"]
        for _ in range(2):
            run(command, source.parent)
        pdf = folder / "paper.pdf"
        aux = folder / "paper.aux"
        structure = pdf_structure(pdf, aux.read_text(encoding="utf-8"),
                                  tex.read_text(encoding="utf-8"), toolchain["pdf_backend"])
        dependencies = project_dependencies(folder / "paper.fls", source.parent, folder)
        out.mkdir(parents=True, exist_ok=True)
        if mode == "md":
            files["paper.md"].write_text(expanded, encoding="utf-8")
        files["paper.tex"].write_bytes(tex.read_bytes())
        files["paper.pdf"].write_bytes(pdf.read_bytes())

    warnings = review_warnings(expanded, raw_abstract)
    warnings.extend(quote_warnings)
    if lead_fixes:
        warnings.append({
            "type": "question_lead_autofixed", "lines": [item["line"] for item in lead_fixes][:10],
            "fixes": lead_fixes[:10],
            "note": "已按章节作用域自动规整小问段首/关键词行（中文数字、加粗、全角空格）；"
                    "行号是 paper.md 源稿行号，改这次不影响编译，但建议按行号回写源稿，"
                    "否则下次重跑仍会重复提示。"})
    if loose_floats:
        warnings.append({"type": "float_placement_rewritten", "specs": loose_floats[:5],
                         "note": "手写的 \\begin{table}[htbp]/[t]/[b] 已强制改为 [H]：表格一旦浮动就会"
                                 "漂到章标题之前、把整章顶空。直通 tex 请直接写 [H]。"})
    warnings.extend(layout_warnings(files["paper.tex"].read_text(encoding="utf-8"), raw_abstract))
    if quality_gate is not None:
        warnings.extend(quality_gate.check(
            raw if mode == "md" else None,
            files["paper.tex"].read_text(encoding="utf-8")))
    if consistency_check is not None:
        warnings.extend(consistency_findings(
            raw, mode, files["paper.tex"].read_text(encoding="utf-8"), inputs))
    if structure["cover_fill"] is not None and structure["cover_fill"] > 0.95:
        warnings.append({"type": "abstract_fill_tight", "fill": structure["cover_fill"],
                         "note": "摘要排到 95% 以上，贴底排版：再多两三行就会把关键词顶到第二页，"
                                 "建议留 2–4 行余量或略降摘要页行距。"})
    if structure.get("short_paper") and (structure["cover_fill"] or 0) < 0.80:
        warnings.append({"type": "abstract_short_demo", "fill": structure["cover_fill"],
                         "note": "当前是 8 页以内的短稿，摘要未占满首页仅作提示；"
                                 "正式论文要把摘要补到首页 80% 以上。"})
    checks = dict(structure["checks"],
                  consistency_ok=not any(item.get("severity") == "error" for item in warnings))
    audit = dict(snapshot, **{key: value for key, value in structure.items() if key != "checks"},
                 checks=checks, warnings=warnings, dependencies=dependencies,
                 files={name: digest(path) for name, path in files.items()})
    report.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("claims", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--input-format", choices=("auto", "md", "tex"), default="auto",
                        help="auto: 按扩展名判断；tex: 跳过 pandoc，直接编译带 claim 标记的 .tex")
    parser.add_argument("--engine", choices=("auto", "xelatex", "lualatex"), default="auto")
    args = parser.parse_args()
    try:
        result = compile_paper(args.source.resolve(), args.claims.resolve(), args.out.resolve(),
                               args.check, args.input_format, args.engine)
    except (OSError, ValueError, KeyError, IndexError, TypeError, ImportError,
            subprocess.SubprocessError) as exc:
        parser.exit(2, f"{exc}\n")
    failures = [name for name, passed in result["checks"].items() if not passed]
    print(f"Pages: {result['pages']}. Bound values: {len(result['claims'])}. "
          f"Engine: {result.get('engine')}, PDF: {result.get('pdf_backend')}.")
    for warning in result.get("warnings", []):
        level = "ERROR" if warning.get("severity") == "error" else "WARN"
        print(f"[{level}] {warning['type']}: {warning['note']}")
    if failures:
        parser.exit(1, "Review required: " + ", ".join(failures) + "\n")


if __name__ == "__main__":
    main()
