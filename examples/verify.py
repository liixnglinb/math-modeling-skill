"""Reproduce the two examples and exercise observable failure cases in a temporary project."""

import json
import math
import os
from pathlib import Path
import re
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
        "**针对问题一，**用探针检查排版，数值为 {{claim:s}}。\n\n"
        "**关键词：**甲；乙；丙\n\n<!-- cumcm:body -->\n\n# 问题重述\n\n探针正文引用资料 [1]。\n\n"
        "# 符号说明\n\n| 序号 | 符号 | 含义 | 单位 |\n| --- | --- | --- | --- |\n"
        "| 1 | $\\Omega$, $R_0$ | 两个符号挤一行 | — |\n| 2 | $P$ | 功率 | kW |\n\n"
        "表 1  符号表\n\n| 指标 | 甲 | 乙 | 丙 | 丁 | 戊 |\n| --- | --- | --- | --- | --- | --- |\n"
        "| 数值 | 1 | 2 | 3 | 4 | 5 |\n\n表 2  宽表\n\n"
        "# AI 工具使用声明\n\n本样稿由脚本生成并复算，仅用于版式测试。\n\n"
        "# 参考文献\n\n[1] 测试专用已引用资料。\n[2] 测试专用孤立资料。\n\n"
        "<!-- cumcm:appendix -->\n\n# 附录　测试说明\n\n探针附录正文。\n",
        encoding="utf-8")
    cli(SCRIPTS / "paper.py", folder / "paper.md", folder / "claims.json", "--out", folder / "build")
    audit = load(folder / "build" / "paper-audit.json")
    kinds = {warning["type"] for warning in audit["warnings"]}
    assert "symbol_row_packed" in kinds, kinds
    assert "table_many_c_columns" in kinds, kinds
    assert "bibliography_orphan" in kinds, kinds
    assert audit["checks"]["consistency_ok"], audit["checks"]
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
    alias_folder = isolated / "alias-integration"
    alias_folder.mkdir()
    for name in ("paper.md", "claims.json", "results.json"):
        shutil.copyfile(folder / name, alias_folder / name)
    save(alias_folder / "glossary.json", {"terms": [
        {"standard": "统一术语", "forbidden_aliases": ["探针正文"]}]})
    alias_command = (SCRIPTS / "paper.py", alias_folder / "paper.md",
                     alias_folder / "claims.json", "--out", alias_folder / "build")
    cli(*alias_command, expected=1, contains="consistency_ok")
    cli(*alias_command, "--check", expected=1, contains="[ERROR] term_alias")
    import pymupdf
    with pymupdf.open(folder / "build" / "paper.pdf") as doc:
        words = doc[1].get_text("words")
    head = [word for word in words if abs(word[1] - words[0][1]) < 3]
    left, right = min(word[0] for word in head), max(word[2] for word in head)
    assert abs((left + right) / 2 - 595.28 / 2) < 12, "一级标题必须居中"
    assert "".join(word[4] for word in head).startswith("一、问题重述"), head


def test_typesetting_spec():
    """版式口径回归：单倍行距、标题字号/间距、摘要 1 行留白、3 列符号表、20 页上限。"""
    assets = SCRIPTS.parent / "assets"
    for name in ("layout.tex", "layout_lualatex.tex"):
        layout = (assets / name).read_text(encoding="utf-8")
        assert "\\linespread{1.0}" in layout, (name, "正文/摘要必须单倍行距")
        assert "\\linespread{1.25}" not in layout and "\\linespread{1.24}" not in layout, name
        assert "font={small,rm,bf}" in layout, (name, "图表题必须宋体+Times 加粗，不能走黑体")
        assert "fontsize{14}{16.8}" in layout, (name, "一级标题四号 14pt")
        assert "摘\\hspace{1em}要" in layout, (name, "“摘　要”字间空一格")
        assert "\\vspace{\\baselineskip}" in layout, (name, "摘要标题段前段后各 1 行")
        assert "beforeskip=6pt" in layout or "{6pt}{6pt}" in layout, (name, "标题段前段后 6pt")
    source = (SCRIPTS / "paper.py").read_text(encoding="utf-8")
    assert '"body_at_most_20_pages"' in source, "正文页数硬校验必须为 20 页"
    assert '"body_at_most_30_pages"' not in source
    # 3 列符号表（符号 | 意义 | 备注·单位）：第一列就是符号列，一行两个符号必须被识别。
    import importlib.util
    spec = importlib.util.spec_from_file_location("paper_sym", SCRIPTS / "paper.py")
    paper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(paper)
    tex = ("\\section{符号说明}\n\\begin{longtable}[]{@{}ccc@{}}\n"
           "$\\Omega$, $R_0$ & 两个符号挤一行 & — \\\\\n\\end{longtable}\n\\clearpage\n")
    assert "symbol_row_packed" in {item["type"] for item in paper.layout_warnings(tex, "")}, \
        "3 列符号表也必须检测到一行多符号"
    # 问题重述/问题提出的小问列举：加粗中文数字 + 1 个全角空格，不许（1）（2）。
    template = (SCRIPTS.parent / "assets" / "paper-template.md").read_text(encoding="utf-8")
    assert "**问题一**\u3000" in template and "**问题二**\u3000" in template, "模板小问列举必须是中文数字+全角空格"
    assert "（1）问题" not in template and "**问题一：**" not in template
    writing = (SCRIPTS.parent / "references" / "writing.md").read_text(encoding="utf-8")
    assert "小问列举格式" in writing and "**问题一**\u3000" in writing
    assert "**问题一**\u3000" in (SCRIPTS.parent / "SKILL.md").read_text(encoding="utf-8")
    print("typesetting spec (single spacing / 14pt headings / 3-col symbols / 20 pages): ok")


def test_question_lead_formats():
    """三处小问引导格式各归其位：摘要“针对问题一，”、重述“**问题一**　”、分析“**问题一：短语**　”。"""
    import importlib.util
    root = SCRIPTS.parent
    template = (root / "assets" / "paper-template.md").read_text(encoding="utf-8")
    writing = (root / "references" / "writing.md").read_text(encoding="utf-8")
    skill = (root / "SKILL.md").read_text(encoding="utf-8")
    # 问题分析的标准示例：中文数字 + 中文冒号 + 主题短语 + 全角空格。
    # 完整示例只保留在 writing.md 与模板里（SKILL.md 瘦身后只放紧凑速查表，见下方断言）。
    lead = "**问题一：确定性条件下的最优购电策略**\u3000"
    for name, text in (("paper-template.md", template), ("writing.md", writing)):
        assert lead in text, (name, "问题分析引导词必须“问题一：主题短语”+ 全角空格")
        assert "**问题一**\u3000" in text, (name, "问题重述引导词必须“问题一”+ 全角空格")
    assert "**问题一：核心主题短语**" in skill and "**问题一**\u3000" in skill, "SKILL 速查表缺三处引导格式"
    # 对照表三条口径必须落在 SKILL.md，防止摘要/重述/分析互相串格式。
    for token in ("**针对问题一，**", "**问题一：核心主题短语**", "微排版速查表"):
        assert token in skill, token
    # 问题分析段末不许挂标点（“问题一：短语：”“问题一：短语，”都是错的）。
    for name, text in (("paper-template.md", template), ("writing.md", writing), ("SKILL.md", skill)):
        assert "**问题一：确定性条件下的最优购电策略：**" not in text, name
        assert "**问题一：**" not in text, name
    # 模板问题分析章不许退回（1）/“对于问题 1，”这类旧写法（注释里的禁令说明先剔掉）。
    import re as _re
    analysis = _re.sub(r"<!--.*?-->", "", template.split("# 问题分析", 1)[1].split("# 模型假设", 1)[0],
                       flags=_re.S)
    for bad in ("（1）", "对于问题 1，", "1. "):
        assert bad not in analysis, ("模板问题分析", bad)
    assert "2.1" not in analysis and "2.2" not in analysis, "问题分析不许做成二级标题"
    # 行为验证：pandoc 出的 \textbf{问题一：…} 必须被换成黑体加粗（宋体加粗不够）。
    spec = importlib.util.spec_from_file_location("paper_lead", SCRIPTS / "paper.py")
    paper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(paper)
    tex = "\\section{问题分析}\n\n\\textbf{问题一：确定性条件下的最优购电策略}\u3000负载已知。\n"
    assert "{\\heiti\\bfseries 问题一：确定性条件下的最优购电策略}" in paper.annotate_tex(tex)
    good = paper.annotate_tex(tex)
    assert "analysis_question_numbering" not in {w["type"] for w in paper.layout_warnings(good, "")}
    for bad_lead in ("\\textbf{对于问题 1，建立优化模型。}", "\\textbf{（1）建立优化模型。}",
                     "\\textbf{问题 1：建立优化模型。}", "\\textbf{问题一}\u3000只有引导词没主题短语。"):
        broken = "\\section{问题分析}\n\n" + bad_lead + "\n\\clearpage\n"
        types = {w["type"] for w in paper.layout_warnings(paper.annotate_tex(broken), "")}
        assert types & {"analysis_question_numbering", "analysis_question_lead_format"}, (bad_lead, types)
    punct = "\\section{问题分析}\n\n\\textbf{问题一：确定性条件下的最优购电策略，}负载已知。\n\\clearpage\n"
    types = {w["type"] for w in paper.layout_warnings(paper.annotate_tex(punct), "")}
    assert "analysis_lead_punctuation" in types, types
    # 黑体字族必须有 AutoFakeBold，否则 SimHei 无粗体字重，“加粗”肉眼不可见。
    for name in ("layout.tex", "layout_lualatex.tex"):
        layout = (root / "assets" / name).read_text(encoding="utf-8")
        assert "SimHei" in layout and layout.count("AutoFakeBold") >= 2, (name, "黑体也要 AutoFakeBold")
    print("question lead formats (abstract / restatement / analysis): ok")


def test_question_lead_normalization():
    """paper.py 只在摘要/重述/分析三节内规整段首，其余章节的“问题一”不得被误改。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("paper_normalize", SCRIPTS / "paper.py")
    paper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(paper)
    source = "\n".join([
        "# 摘要", "",
        "**针对问题 1，** 建立模型。",
        "针对问题2,给出结果。",
        "**关键词**：应急配送；选址", "",
        "# 问题重述", "",
        "## 问题提出", "",
        "**问题1**：在已知条件下……",
        "问题二、考虑随机波动。",
        "问题三中还有综合调度。", "",
        "# 问题分析", "",
        "**问题1：确定性最优购电**  负载已知。",
        "问题二: 不确定性下的滚动策略  逐日变化。", "",
        "# 附录", "",
        "问题一 这里只是正文提及，不该被改。",
    ])
    fixed, fixes = paper.normalize_question_leads(source)
    assert "**针对问题一，**建立模型。" in fixed
    assert "**针对问题二，**给出结果。" in fixed
    assert "**关键词**\u3000应急配送；选址" in fixed
    assert "**问题一**\u3000在已知条件下……" in fixed
    assert "**问题二**\u3000考虑随机波动。" in fixed
    assert "问题三中还有综合调度。" in fixed, "正文续写段不能被当成列举段"
    assert "**问题一：确定性最优购电**\u3000负载已知。" in fixed
    assert "**问题二：不确定性下的滚动策略**\u3000逐日变化。" in fixed
    assert fixed.rstrip().endswith("问题一 这里只是正文提及，不该被改。"), "附录里不得被全局替换"
    assert all(item["line"] > 0 for item in fixes)
    assert {item["section"] for item in fixes} <= {"abstract", "restate", "analysis"}
    print("question lead auto-normalization (scoped to abstract/restatement/analysis): ok")


def test_assumption_format():
    """模型假设：引导语 + “假设一：……”独占一段加粗 + 依据另起一段，禁 1./（1）列表。"""
    import importlib.util
    root = SCRIPTS.parent
    template = (root / "assets" / "paper-template.md").read_text(encoding="utf-8")
    writing = (root / "references" / "writing.md").read_text(encoding="utf-8")
    skill = (root / "SKILL.md").read_text(encoding="utf-8")
    chapter = template.split("# 模型假设", 1)[1].split("# 符号说明", 1)[0]
    assert "针对本题题设条件与实际建模需要，提出以下假设：" in chapter
    assert "**假设一：微网不具备向外部电网售电的能力。**" in chapter
    assert "**假设二：储能充电和放电效率均为 90%。**" in chapter
    assert "1. ……" not in chapter and "（1）" not in chapter.replace("（1）（2）", ""), "模板假设章不许留列表占位"
    # 三份文档口径一致：都写“假设一：”两段式；SKILL 瘦身后只保留速查表写法。
    assert "假设一：核心假设一句话概括。" in writing
    assert "**假设一：一句话概括。**" in skill and "假设一" in skill, "SKILL 速查表要保留假设两段式"
    for name, text in (("writing.md", writing), ("SKILL.md", skill)):
        assert "假设一：" in text, name
    assert "假设一：微网不具备向外部电网售电的能力。" in writing, "writing.md 要给完整两段示例"
    assert "模型假设用 `1. 2. 3.` 编号" not in skill, "旧红线（1.2.3. 编号）必须删掉"
    assert "假设部分**不要乱加粗**" not in writing, "旧“假设不加粗”条款必须删掉"
    # 版式检查：列表编号 / 未加粗主句 / 主句缺句号 都要点名，合规稿一条都不报。
    spec = importlib.util.spec_from_file_location("paper_assume", SCRIPTS / "paper.py")
    paper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(paper)
    good = ("\\section{模型假设}\n\n针对本题题设条件与实际建模需要，提出以下假设：\n\n"
            "\\textbf{假设一：微网不具备向外部电网售电的能力。}\n\n题面未提供售电信息。\n\n"
            "\\textbf{假设二：储能充电和放电效率均为 90\\%。}\n\n往返效率 81\\%。\n\n\\clearpage\n")
    types = {w["type"] for w in paper.layout_warnings(good, "")}
    assert not {t for t in types if t.startswith("assumption_")}, types
    bads = {
        "assumption_list_numbering": "1. 微网不具备向外部电网售电的能力。\n",
        "assumption_lead_not_bold": "假设一：微网不具备向外部电网售电的能力。\n",
        "assumption_lead_period": "\\textbf{假设一：微网不具备向外部电网售电的能力}\n",
    }
    for expected, body in bads.items():
        bad = "\\section{模型假设}\n\n针对本题题设条件提出以下假设：\n\n" + body + "\n\\clearpage\n"
        found = {w["type"] for w in paper.layout_warnings(bad, "")}
        assert expected in found, (expected, found)
    # 一致性审计要按中文数字归并：假设一 / 假设 1 / A1 视为同一条，旧 1. 列表仍兼容。
    cc_spec = importlib.util.spec_from_file_location("cc_assume", SCRIPTS / "consistency_check.py")
    cc = importlib.util.module_from_spec(cc_spec)
    cc_spec.loader.exec_module(cc)
    labels = cc.assumption_labels("**假设一：**略\n\n假设 2：略\n\nA3 略\n")
    assert set(labels) == {"假设1", "假设2", "A3"}, labels
    assert set(cc.assumption_labels("1. 微网不售电\n2、效率 90%\n")) == {"假设1", "假设2"}
    assert cc.assumption_labels("0.9 的来源见题面。") == {}, "小数不能被当成假设编号"
    text = "# 模型假设\n\n**假设一：**略\n\n# 模型评价与改进\n\n假设 1 成立。\n"
    findings = cc.assumption_check(text, None, assumptions_text="**假设一：**略\n\n假设 2：略\n")
    assert findings and findings[0]["assumptions"] == ["假设二"], findings
    print("assumption format (lead paragraph + rationale paragraph): ok")


def test_cross_platform_fonts_and_pandoc():
    """跨平台兜底：pandoc 高亮开关随版本、Linux 走思源 fontset=none、makecell 兜底安全。"""
    import importlib.util
    root = SCRIPTS.parent
    spec = importlib.util.spec_from_file_location("paper_xp", SCRIPTS / "paper.py")
    paper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(paper)

    # 1) 高亮开关探测：新版 pandoc 用 --syntax-highlighting=none，老版回退 --no-highlight。
    class _Result:
        def __init__(self, text):
            self.stdout, self.stderr = text, ""

    real_run = paper.subprocess.run
    try:
        paper._PANDOC_HELP.clear()
        paper.subprocess.run = lambda *a, **k: _Result("  --syntax-highlighting=STYLE\n")
        assert paper.pandoc_highlight_args() == ["--syntax-highlighting=none"]
        paper._PANDOC_HELP.clear()
        paper.subprocess.run = lambda *a, **k: _Result("  --no-highlight  disable highlighting\n")
        assert paper.pandoc_highlight_args() == ["--no-highlight"], "老版 pandoc 必须回退 --no-highlight"
        paper._PANDOC_HELP.clear()
        paper.subprocess.run = lambda *a, **k: _Result("")
        assert paper.pandoc_highlight_args() == ["--no-highlight"], "探测失败也不能用新参数"
    finally:
        paper.subprocess.run = real_run
        paper._PANDOC_HELP.clear()
    assert paper.pandoc_highlight_args() in (["--syntax-highlighting=none"], ["--no-highlight"])

    # 2) Linux 思源模式：有 Noto 返回 none，并给出显式字体配置；没有则退回 fandol。
    class _NoFontFile:
        def __init__(self, *args, **kwargs):
            pass

        def exists(self):
            return False

    real_path, real_has = paper.Path, paper.has_font_family
    try:
        paper.Path = _NoFontFile
        paper.has_font_family = lambda name: name == paper.NOTO_SERIF
        assert paper.cjk_fontset() == "none", "Linux 探测到思源应走 fontset=none"
        lines = "\n".join(paper.cjk_header_lines())
        assert "\\setCJKmainfont[AutoFakeBold=2.2]{Noto Serif CJK SC}" in lines
        assert "\\setCJKsansfont[AutoFakeBold=2.2]{Noto Serif CJK SC}" in lines, "缺黑体时退回宋体"
        assert "\\setCJKfamilyfont{song}" in lines and "\\setCJKfamilyfont{hei}" in lines
        assert "\\def\\heiti" in lines and "\\def\\songti" in lines, "fontset=none 下必须补字族命令"
        paper.has_font_family = lambda name: False
        assert paper.cjk_fontset() == "fandol", "没有思源必须退回 fandol"
        assert paper.cjk_header_lines() == []
    finally:
        paper.Path, paper.has_font_family = real_path, real_has

    # 3) makecell 兜底不能再把 #1/#2 写进 \IfFileExists 的假分支（会 Illegal parameter number）。
    for name in ("layout.tex", "layout_lualatex.tex"):
        layout = (root / "assets" / name).read_text(encoding="utf-8")
        assert "\\newif\\ifcumcmMakecell" in layout, name
        assert "\\ifcumcmMakecell" in layout and "\\fi" in layout, name
        assert not re.search(r"\\IfFileExists\{makecell\.sty\}\{[^\n]*\}\{\\providecommand", layout), \
            (name, "#1/#2 不能出现在 \\IfFileExists 的参数里")
        assert "\\providecommand{\\makecell}[2][c]" in layout, name

    # 4) 两个 layout 的题目行都要加粗（黑体 + \bfseries），否则两边封面观感不一致。
    layout = (root / "assets" / "layout.tex").read_text(encoding="utf-8")
    assert re.search(r"\\heiti\\zihao\{3\}\\bfseries\\@title", layout), "ctex 版题目行缺 \\bfseries"
    fallback = (root / "assets" / "layout_lualatex.tex").read_text(encoding="utf-8")
    assert re.search(r"\\heiti\\bfseries\\@title", fallback)
    print("cross-platform fonts / pandoc highlight / makecell fallback: ok")


def test_symbol_table_alignment():
    """符号表：混合对齐（|:---:|:---|:---:|）要保留为 clc，全同对齐仍统一居中。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("paper_sym2", SCRIPTS / "paper.py")
    paper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(paper)
    mixed = ("\\section{符号说明}\n\\begin{longtable}[]{@{}clc@{}}\n"
             "\\toprule\\noalign{}\n符号 & 意义 & 单位\\\\\n\\midrule\\endhead\n"
             "$x$ & 决策 & — \\\\\n\\bottomrule\\noalign{}\\endlastfoot\n\\end{longtable}\n\\clearpage\n")
    out = paper.annotate_tex(mixed)
    assert "@{\\hspace{1.2em}\\extracolsep{\\fill}}clc@{\\hspace{1.2em}}" in out, out
    same = "\\begin{longtable}[]{@{}lll@{}}\n甲 & 乙 & 丙\\\\\n\\end{longtable}\n\\clearpage\n"
    assert "@{\\hspace{1.2em}\\extracolsep{\\fill}}ccc@{\\hspace{1.2em}}" in paper.annotate_tex(same)
    # 跨页“续下页”的列数要按 l/c/r 总数算，混合对齐不能少算一列。
    long = ("\\begin{longtable}[]{@{\\hspace{1.2em}\\extracolsep{\\fill}}clc@{\\hspace{1.2em}}}\n"
            "\\toprule\\noalign{}\n符号 & 意义 & 单位\\\\\n\\midrule\\endhead\n"
            "$x$ & 决策 & — \\\\\n\\bottomrule\\noalign{}\n\\endlastfoot\n\\end{longtable}\n")
    assert "\\multicolumn{3}{r}" in paper.continued_footer(long), paper.continued_footer(long)
    # 模板与文档口径：对齐行、无量纲破折号。
    template = (SCRIPTS.parent / "assets" / "paper-template.md").read_text(encoding="utf-8")
    assert "|:---:|:---|:---:|" in template
    assert "| $x_t$ | 第 $t$ 时段决策变量 | — |" in template, "无量纲示例必须填 —"
    writing = (SCRIPTS.parent / "references" / "writing.md").read_text(encoding="utf-8")
    assert "|:---:|:---|:---:|" in writing
    print("symbol table alignment (center / left / center): ok")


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

    # 换 Agent 实测暴露的三项：subject to 公式墙、千分位混用、结果表无单位。
    wall = ("# 模型建立\n\n所有约束平铺成 subject to 一串公式：\n\n"
            "$$a=1$$\n\n$$b=2$$\n\n$$c=3$$\n\n$$d=4$$\n")
    kinds = {item["type"] for item in gate.check(markdown=wall)}
    assert "formula_wall" in kinds, kinds
    thousand = "# 结果\n\n第一年用电 12 000 kWh，第二年 15,000 kWh。\n"
    kinds = {item["type"] for item in gate.check(markdown=thousand)}
    assert "thousand_separator_mixed" in kinds, kinds
    no_unit = ("# 求解结果\n\n表 1 各时段出力\n\n| 时段 | 光伏 | 风电 |\n| --- | --- | --- |\n"
               "| 1 | 120 | 80 |\n| 2 | 135 | 92 |\n")
    kinds = {item["type"] for item in gate.check(markdown=no_unit)}
    assert "table_missing_unit" in kinds, kinds
    qualitative = ("# 方案对比\n\n表 2 方案优劣\n\n| 方案 | 优点 | 风险 |\n| --- | --- | --- |\n"
                   "| 甲 | 快 | 高 |\n| 乙 | 稳 | 低 |\n")
    kinds = {item["type"] for item in gate.check(markdown=qualitative)}
    assert "table_missing_unit" not in kinds, kinds
    contest = ("# 摘要\n\n本文以 2026 年高教社杯全国大学生数学建模竞赛 A 题为背景。\n\n"
               "<!-- cumcm:body -->\n\n# 问题重述\n\n正文。\n")
    kinds = {item["type"] for item in gate.check(markdown=contest)}
    assert "abstract_contamination" in kinds, kinds


def test_consistency_check(isolated):
    """术语别名、孤立/越界文献、未登记符号和未复核假设都能被静态检查捕获。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("consistency", SCRIPTS / "consistency_check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    folder = isolated / "consistency"
    folder.mkdir()
    glossary = folder / "glossary.json"
    save(glossary, {"terms": [{"standard": "最小包围圆", "forbidden_aliases": ["最小外接圆"]}]})
    symbols = folder / "symbols.md"
    symbols.write_text("| 符号 | 含义 |\n| --- | --- |\n| $x_i$ | 决策变量 |\n", encoding="utf-8")
    assumptions = folder / "assumptions.md"
    assumptions.write_text("A1 需求确定。A2 误差有界。\n", encoding="utf-8")
    dirty = (
        "# 摘要\n\n本文采用最小外接圆描述覆盖范围。\n\n"
        "# 模型建立\n\n方法差异见文献 [1]，另一个来源见 [4]。"
        "$z_i=1$，$z_i=2$，$z_i=3$。\n\n"
        "# 模型评价与局限性\n\n仅复核 A1，没有复核另一条假设。\n\n"
        "# 参考文献\n\n[1] 测试专用已引用资料。\n[2] 测试专用孤立资料。\n[3] 另一条孤立资料。\n"
    )
    findings = module.check(markdown=dirty, glossary=glossary, symbols=symbols,
                            assumptions=assumptions)
    kinds = {item["type"] for item in findings}
    assert {"term_alias", "bibliography_orphan", "citation_undefined",
            "symbol_unregistered", "assumption_consistency_review"} <= kinds, kinds
    alias = next(item for item in findings if item["type"] == "term_alias")
    assert alias["lines"] == [3] and alias["severity"] == "error", alias
    orphan = next(item for item in findings if item["type"] == "bibliography_orphan")
    assert orphan["references"] == [2, 3], orphan
    undefined = next(item for item in findings if item["type"] == "citation_undefined")
    assert undefined["citations"] == [4], undefined
    source = folder / "paper.md"
    source.write_text(dirty, encoding="utf-8")
    report = folder / "consistency.json"
    cli(SCRIPTS / "consistency_check.py", source, "--glossary", glossary,
        "--symbols", symbols, "--assumptions", assumptions, "--json", report,
        expected=1, contains="[ERROR] term_alias")
    assert load(report)["errors"] == 1

    clean = dirty.replace("最小外接圆", "最小包围圆").replace("，另一个来源见 [4]", "，补充对话见 [2-3]")
    clean = clean.replace("仅复核 A1，没有复核另一条假设", "A1 与 A2 均在失效实验中复核")
    clean = clean.replace("$z_i", "$x_i")
    findings = module.check(markdown=clean, glossary=glossary, symbols=symbols,
                            assumptions=assumptions)
    assert not findings, findings
    interval = "容量位于 [1200, 10800]，SOC 放宽至 [0, 12000]，方法见 [1]。\n# 参考文献\n[1] 已引用。"
    assert not module.check(markdown=interval), "数值区间不能误判为文献编号"
    unicode_symbols = folder / "symbols_unicode.md"
    unicode_symbols.write_text("| η | 效率 |\n| E[k] | 储电量 |\n", encoding="utf-8")
    assert not module.symbol_check("$\\eta=0.9$，$E_k=1$，$\\eta=0.9$，$E_k=2$，$\\eta=0.9$，$E_k=3$。",
                                   unicode_symbols), "Unicode 希腊字母与 E[k] 应视为已登记"
    ordered_assumptions = folder / "assumptions_ordered.md"
    ordered_assumptions.write_text("1. 需求确定。\n2. 误差有界。\n", encoding="utf-8")
    reminder = module.assumption_check("# 模型评价与局限性\n\n没有逐项复核。", ordered_assumptions)
    assert reminder[0]["assumptions"] == ["假设一", "假设二"], reminder
    # 新口径：中文数字主句也要被识别，且“假设一 / 假设 1 / A1”归并成同一条。
    chinese = folder / "assumptions_chinese.md"
    chinese.write_text("**假设一：需求确定。**\n\n依据。\n\n**假设二：误差有界。**\n\n依据。\n",
                       encoding="utf-8")
    reminder = module.assumption_check("# 模型评价与局限性\n\n假设 1 已复核。", chinese)
    assert reminder[0]["assumptions"] == ["假设二"], reminder
    assert not module.assumption_check("# 模型评价与局限性\n\nA1、A2 都已复核。",
                                       folder / "assumptions_a.md"
                                       if (folder / "assumptions_a.md").write_text(
                                           "A1 需求确定。\nA2 误差有界。\n", encoding="utf-8") else None)

    tex = ("正文引用 \\cite{known,missing}。\n\\section*{参考文献}\n"
           "\\begin{thebibliography}{9}\n\\bibitem{known} 已引用资料。\n"
           "\\bibitem{orphan} 孤立资料。\n\\end{thebibliography}")
    kinds = {item["type"] for item in module.check(tex=tex)}
    assert {"citation_undefined", "bibliography_orphan"} <= kinds, kinds


def test_quote_normalization():
    """引号配对：直引号/错配右引号自动纠正，代码与公式不动，「」混用告警；关键词间距固定。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("paper_quotes", SCRIPTS / "paper.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    text, warnings = mod.normalize_quotes('他说"你好"，又补了一句"再见"。')
    assert text == "他说“你好”，又补了一句“再见”。", text
    assert not warnings
    text, _ = mod.normalize_quotes("错配的右引号”你好“必须纠正。")
    assert "“你好”" in text, text
    adjacent = "从“会员差异”转向“包含 `规则` 的细分分析”，再到”投放方案“。"
    text, _ = mod.normalize_quotes(adjacent)
    assert text == adjacent.replace("”投放方案“", "“投放方案”"), text
    protected = '行内 `"code"` 不动。\n\n```python\ns = "raw"\n```\n\n公式 $"x"$ 也不动。'
    text, _ = mod.normalize_quotes(protected)
    assert text == protected, text
    text, warnings = mod.normalize_quotes("直角引号「甲」与弯引号“乙”混用。")
    assert {item["type"] for item in warnings} == {"quote_style_mixed"}, warnings
    yaml = '---\ntitle: "应急配送"\n---\n\n正文"甲"。'
    text, _ = mod.normalize_quotes(yaml)
    assert text.startswith('---\ntitle: "应急配送"\n---'), "YAML 语法引号不能被改写"
    assert "“甲”" in text, text
    tex = "\\textbf{关键词：}\u3000\u3000\u3000甲\u3000\u3000乙\u3000\u3000丙\n\n下一段"
    out = mod.normalize_keywords(tex)
    assert "\\textbf{关键词：}\u3000甲\u3000\u3000乙\u3000\u3000丙" in out, out


def test_caption_syntax():
    """Pandoc 风格“: 标题”表题行必须被拦截；规范表题放行。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("paper_caption", SCRIPTS / "paper.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    base = ("# 摘要\n\n正文。\n\n<!-- cumcm:body -->\n\n# 问题重述\n\n"
            "| 甲 | 乙 |\n| --- | --- |\n| 1 | 2 |\n\n"
            "{caption}\n\n<!-- cumcm:appendix -->\n\n# 附录\n\n代码。")
    mod.validate_markdown(base.format(caption="表 1  规范表题"))
    try:
        mod.validate_markdown(base.format(caption=": Pandoc 风格表题"))
    except ValueError as exc:
        assert "表题" in str(exc), exc
    else:
        raise AssertionError("Pandoc 风格表题行未被拦截")


def test_figure_table_range():
    """图表引用越界/跳号是 error：正文引表 9 但只有 1 张表，必须阻塞。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("consistency_range", SCRIPTS / "consistency_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    md = "# 摘要\n\n如表 9 所示。\n\n<!-- cumcm:body -->\n\n# 模型建立\n\n见表 9。\n"
    tex = "\\begin{longtable}[]{@{}ll@{}}\n甲 & 乙\\\\\n\\end{longtable}\n"
    findings = mod.check(markdown=md, tex=tex)
    hit = next(item for item in findings if item["type"] == "figure_table_ref_range")
    assert hit["severity"] == "error" and hit["over"] == [9] and hit["actual"] == 1, hit
    skipped = "# 正文\n\n表 1  甲\n\n| a |\n| --- |\n| 1 |\n\n表 3  乙\n\n| a |\n| --- |\n| 2 |\n"
    findings = mod.check(markdown=skipped)
    assert any(item["type"] == "figure_table_ref_range" and item.get("sequence") == [1, 3]
               for item in findings), findings
    clean = "# 正文\n\n如表 1 所示。\n\n表 1  甲\n\n| a |\n| --- |\n| 1 |\n"
    assert not mod.check(markdown=clean, tex=tex), "编号在界内不应报错"


def test_bib_and_abstract_purity():
    """书目末尾括号自述、摘要里的赛事名/年份/源码文件名都要被告警。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("gate_purity", SCRIPTS / "quality_gate.py")
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    md = ("# 摘要\n\n本文方法见 src/solve.py。\n\n<!-- cumcm:body -->\n\n# 模型建立\n\n正文。\n\n"
          "# 参考文献\n\n[1] 测试资料。（本文借鉴其分层思路）\n[2] 另一资料。\n")
    kinds = {item["type"] for item in gate.check(markdown=md)}
    assert "bib_inline_comment" in kinds, kinds
    assert "abstract_contamination" in kinds, kinds
    md2 = ("# 摘要\n\n本文以 2026 年高教社杯全国大学生数学建模竞赛 C 题为背景。\n\n"
           "<!-- cumcm:body -->\n\n# 模型建立\n\n正文。\n\n"
           "# 参考文献\n\n[1] 测试资料。\n")
    kinds = {item["type"] for item in gate.check(markdown=md2)}
    assert "abstract_contamination" in kinds, kinds
    assert "bib_inline_comment" not in kinds, kinds
    clean = ("# 摘要\n\n本文针对应急配送问题建立整数规划模型。\n\n<!-- cumcm:body -->\n\n"
             "# 模型建立\n\n正文。\n\n# 参考文献\n\n[1] 测试资料。\n")
    kinds = {item["type"] for item in gate.check(markdown=clean)}
    assert "abstract_contamination" not in kinds and "bib_inline_comment" not in kinds, kinds


def test_appendix_numbering(isolated):
    """AI 声明/参考文献/附录无编号居中；附录子节显示“附录 A/B”，不继承“10.1”。"""
    folder = isolated / "appendix"
    shutil.copytree(EXAMPLES / "optimization", folder, ignore=shutil.ignore_patterns("build", "*.pdf"))
    paper = folder / "paper.md"
    text = paper.read_text(encoding="utf-8")
    assert "# 附录" in text
    text = text.rstrip() + "\n\n## 复现代码\n\n核心求解代码见支撑材料。\n\n## 数据清单\n\n题给数据与口径说明。\n"
    paper.write_text(text, encoding="utf-8")
    cli(SCRIPTS / "paper.py", paper, folder / "claims.json", "--out", folder / "build")
    report = load(folder / "build" / "paper-audit.json")
    assert all(report["checks"].values()), report["checks"]
    tex = (folder / "build" / "paper.tex").read_text(encoding="utf-8")
    assert "\\cumcmAppendixNumbering" in tex, "附录编号重置宏缺失"
    assert re.search(r"\\section\*\{附录[^{}]*\}", tex), "附录章必须无编号"
    assert re.search(r"\\section\*\{AI\s*工具使用[^{}]*\}", tex), "AI 声明章必须无编号"
    assert not re.search(r"\\section\{(参考文献|AI\s*工具使用|附录)", tex), "不得占用正文一级章号"
    import pymupdf
    with pymupdf.open(folder / "build" / "paper.pdf") as doc:
        full = re.sub(r"\s+", "", "".join(page.get_text() for page in doc))
    assert "附录A复现代码" in full, "附录子节应显示为 附录 A"
    assert "附录B数据清单" in full, "第二个附录子节应显示为 附录 B"
    assert not re.search(r"\d+\.\d+附录", full), "附录子节继承了正文章号（如 10.1 附录 A）"


def test_log_axis():
    """set_log_axis：次刻度一律不写文字，主刻度是普通数字，draw 不产生叠字。"""
    import importlib.util
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import NullFormatter, ScalarFormatter
    spec = importlib.util.spec_from_file_location("plot_style_log",
                                                  SCRIPTS.parent / "assets" / "plot_style.py")
    style = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(style)
    fig, ax = plt.subplots()
    ax.plot([1, 10, 100, 1000], [1, 2, 3, 4])
    style.set_log_axis(ax, axis="x")
    assert isinstance(ax.xaxis.get_major_formatter(), ScalarFormatter)
    assert isinstance(ax.xaxis.get_minor_formatter(), NullFormatter)
    fig.canvas.draw()
    assert all(not label.get_text() for label in ax.xaxis.get_minorticklabels()), "次刻度不许有文字"
    assert not any("×" in label.get_text() for label in ax.xaxis.get_majorticklabels()), "主刻度不许科学计数法"
    style.set_log_axis(ax, axis="y", ticks=[1, 2, 3, 4])
    fig.canvas.draw()
    assert [label.get_text() for label in ax.yaxis.get_majorticklabels() if label.get_text()]
    plt.close(fig)


def test_figure_routing_assets():
    """亮点图分级路由文档 + 两套 HTML 模板 + annotation_headroom 留白兜底。"""
    import importlib.util
    assets = SCRIPTS.parent / "assets"
    tpl = assets / "flowchart_templates"
    algo = (tpl / "algo_flowchart_template.html").read_text(encoding="utf-8")
    assert 'name="cumcm-canvas"' in algo
    for marker in ("ellipse", "para", "diamond", "branch-a", "branch-b", ">是<", ">否<"):
        assert marker in algo, marker
    roadmap = (tpl / "tech_roadmap_template.html").read_text(encoding="utf-8")
    for marker in ("mcard", "dashed-link", "branches", "总科学假设", "实验和敏感度分析验证假设"):
        assert marker in roadmap, marker
    doc = (SCRIPTS.parent / "references" / "figures.md").read_text(encoding="utf-8")
    for marker in ("第一优先级", "第二优先级", "标准 A", "标准 B", "标准 C",
                   "图内不许有文字", "绝不用生图模型伪造数据曲线",
                   "渲染超过 60 秒", "立即无缝切到 `flowchart_tikz.tex`"):
        assert marker in doc, marker
    # 路由已反转：技术路线图/流程图的主选必须是模板；生图模型只许出现在图 1 那一行。
    table = doc.split("## 一、按图的类型选工具", 1)[1].split("## 二、", 1)[0]
    for row in ("总技术路线图", "算法求解流程图"):
        line = next(item for item in table.splitlines() if row in item)
        first = line.split("|")[2]
        assert "html" in first.lower(), (row, first)
        assert "**生图" not in first and "取消生图路线" in line, (row, line)
    allowed = [l for l in table.splitlines() if "仅限图 1" in l]
    assert len(allowed) == 1 and "背景场景" in allowed[0], allowed
    assert not [l for l in table.splitlines() if "生图" in l and "绝不用" not in l
                and "取消" not in l and "仅限图 1" not in l and "不再有" not in l], "其他图型不许再走生图"
    spec = importlib.util.spec_from_file_location("plot_style_headroom", assets / "plot_style.py")
    style = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(style)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots()
    ax.set_ylim(0, 10)
    style.annotation_headroom(ax, fraction=0.05)   # 小于 0.15 也按 0.15 兜底
    assert abs(ax.get_ylim()[1] - 11.5) < 1e-9
    style.annotation_headroom(ax, fraction=0.3)
    assert abs(ax.get_ylim()[1] - 14.95) < 1e-9
    plt.close(fig)
    print("figure routing assets + annotation headroom: ok")


def test_dual_key_value_table():
    """两列键值表：左右两组对偶 + 中间双竖线；短表与长文本表保持原样。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("paper_dual", SCRIPTS / "paper.py")
    paper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(paper)

    def build(rows):
        body = "\\begin{longtable}[]{@{\\hspace{1.2em}\\extracolsep{\\fill}}cc@{\\hspace{1.2em}}}\n"
        body += "\\toprule\\noalign{}\n参数 & 取值 \\\\\n\\midrule\\noalign{}\n\\endhead\n"
        body += "\\bottomrule\\noalign{}\n\\endlastfoot\n"
        body += "".join(f"{left} & {right} \\\\\n" for left, right in rows)
        return body + "\\end{longtable}\n"

    six = [("最大容量", "12 000 kWh"), ("可用电量范围", "1 200~10 800 kWh"),
           ("最大充放电功率", "5 000 kW"), ("充电效率", "90\\%"),
           ("放电效率", "90\\%"), ("初始电量", "6 000 kWh")]
    out = paper.dualize_key_value_tables(build(six))
    assert "cc||cc" in out, out[:200]
    assert "参数 & 取值 & 参数 & 取值" in out
    assert "最大容量 & 12 000 kWh & 充电效率 & 90\\%" in out
    assert "最大充放电功率 & 5 000 kW & 初始电量 & 6 000 kWh" in out
    rows = [l for l in out.splitlines()
            if l.count(" & ") == 3 and l.endswith("\\\\") and "参数 & 取值" not in l]
    assert len(rows) == 3, out   # 3 行数据，不再多出空位置

    five = six[:5]
    out = paper.dualize_key_value_tables(build(five))
    assert "cc||cc" in out and "\\hspace*{0pt}" in out, "奇数行右半末格应留空"

    long_cell = [("口径说明", "这是一段明显超过二十四个字的说明文字用于验证脚本不拆分长文本表"),
                 ("数据来源", "题给附件"), ("处理方式", "按小时对齐"), ("备注", "无")]
    assert paper.dualize_key_value_tables(build(long_cell)).count("||") == 0

    short = build(six[:2])
    assert paper.dualize_key_value_tables(short).count("||") == 0, "不足 4 行不拆"
    print("dual key-value table: ok")


def test_hard_gates(isolated):
    """防绕过硬门禁：目录页/首页页码、缺 AI 声明/文献零引用、图表题冒号、日期轴叠字。"""
    folder = isolated / "gates"
    folder.mkdir()
    (folder / "results.json").write_text(json.dumps({"score": 1.234}), encoding="utf-8")
    (folder / "claims.json").write_text(json.dumps({
        "s": {"file": "results.json", "key": "/score", "question": "Q1",
              "evidence": "solve.py", "format": ".2f"}}), encoding="utf-8")

    # ① 目录页 + 首页页码：两个硬检查都必须 false（退出码 1）。
    (folder / "paper.md").write_text(
        "---\ntitle: \"门禁探针\"\n---\n\n# 摘要\n\n"
        "**针对问题一，**门禁探针摘要，数值 {{claim:s}}。\n\n"
        "**关键词：**甲；乙；丙\n\n"
        "```{=latex}\n\\tableofcontents\n\\vfill\n\\begin{center}1\\end{center}\n```\n\n"
        "<!-- cumcm:body -->\n\n# 问题与数据\n\n探针正文，不提任何图表。\n\n"
        "<!-- cumcm:appendix -->\n\n# 附录　测试\n\n附录正文。\n",
        encoding="utf-8")
    output = cli(SCRIPTS / "paper.py", folder / "paper.md", folder / "claims.json",
                 "--out", folder / "build", expected=1)
    assert "no_generated_toc" in output and "no_page_number_on_cover" in output, output

    # ② 缺 AI 声明 + 文献零引用：两条硬检查都要拦住。
    (folder / "paper.md").write_text(
        "---\ntitle: \"门禁探针\"\n---\n\n# 摘要\n\n"
        "**针对问题一，**门禁探针摘要，数值 {{claim:s}}。\n\n"
        "**关键词：**甲；乙；丙\n\n<!-- cumcm:body -->\n\n# 问题与数据\n\n"
        "探针正文，只说“如表 1 给出结论”，不写方括号引用。\n\n"
        "# 参考文献\n\n[1] 一条从来没人引用过的文献。\n\n"
        "<!-- cumcm:appendix -->\n\n# 附录　测试\n\n附录正文。\n",
        encoding="utf-8")
    output = cli(SCRIPTS / "paper.py", folder / "paper.md", folder / "claims.json",
                 "--out", folder / "build", expected=1)
    assert "has_ai_declaration" in output, output
    assert "bibliography_cited_in_body" in output, output

    # ③ 图表题带冒号：硬拦截。
    (folder / "paper.md").write_text(
        "---\ntitle: \"门禁探针\"\n---\n\n# 摘要\n\n"
        "**针对问题一，**门禁探针摘要，数值 {{claim:s}}。\n\n"
        "**关键词：**甲；乙；丙\n\n<!-- cumcm:body -->\n\n# 问题与数据\n\n"
        "图 1：带冒号的图题是硬伤。\n\n"
        "# AI 工具使用声明\n\n本样稿由脚本生成，仅用于门禁测试。\n\n"
        "<!-- cumcm:appendix -->\n\n# 附录　测试\n\n附录正文。\n",
        encoding="utf-8")
    output = cli(SCRIPTS / "paper.py", folder / "paper.md", folder / "claims.json",
                 "--out", folder / "build", expected=1)
    assert "no_colon_in_captions" in output, output

    # ④ 日期轴叠字检测：密集月度刻度默认重叠，set_date_axis 后归零。
    import importlib.util
    import matplotlib
    matplotlib.use("Agg")
    spec = importlib.util.spec_from_file_location("plot_style_probe",
                                                  EXAMPLES.parent / "cumcm-paper" / "assets" / "plot_style.py")
    plot_style = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plot_style)
    import datetime as dt
    import matplotlib.pyplot as plt
    plot_style.setup_pub_style()
    days = [dt.date(2025, 1, 1) + dt.timedelta(days=15 * index) for index in range(24)]
    fig, ax = plt.subplots(figsize=(3.3, 2.6))
    ax.plot(days, list(range(24)))
    assert plot_style.check_tick_overlap(fig), "18 个月以上密集日期轴必须被检出重叠"
    plot_style.set_date_axis(ax, max_ticks=6)
    assert not plot_style.check_tick_overlap(fig), "set_date_axis 之后不应再有刻度重叠"
    plt.close(fig)
    print("hard gates (toc/cover number/AI/citation/caption colon/date ticks): ok")


def test_cross_platform_fallbacks(isolated):
    """无 PyMuPDF 走 poppler、直通 tex 的参考文献/表格识别、僵尸锁自动清理。"""
    import importlib.util
    from unittest import mock

    def load(name):
        spec = importlib.util.spec_from_file_location(f"{name}_probe", SCRIPTS / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    class FakeRun:
        def __init__(self, stdout, returncode=0):
            self.stdout, self.returncode = stdout, returncode

    def fake_run(command, **kwargs):
        if Path(str(command[0])).name.startswith("pdftotext"):
            return FakeRun("第一页正文段落。\n\f第二页正文段落。\n\f")
        if Path(str(command[0])).name.startswith("pdfinfo"):
            return FakeRun("Title: 测试稿\nAuthor: 张三\nPages: 2\n")
        raise AssertionError(command)

    fake_pdf = isolated / "fallback.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")

    package = load("package")
    originality = load("originality")
    with mock.patch.dict("sys.modules", {"pymupdf": None}), \
            mock.patch("subprocess.run", fake_run):
        text, meta = package.pdf_text_and_meta(fake_pdf)
        passages, missing = originality.load_passages(fake_pdf)
    assert "第一页正文段落" in text and "第二页正文段落" in text, text
    assert meta.get("author") == "张三" and meta.get("title") == "测试稿", meta
    assert any("第一页正文段落" in item.text for item in passages), passages
    assert {item.location.split(":")[0] for item in passages} >= {"p.1", "p.2"}, passages
    assert not missing, missing

    # 直通 tex：cumcmrefs / "\item[{[1]}]" 与 \begin{table}+\begin{tabular} 不该被误报。
    consistency = load("consistency_check")
    tex = "\n".join([
        "\\section*{问题重述}",
        "文献[1]支撑本节结论。",
        "\\begin{table}[H]\\centering",
        "\\begin{tabular}{cc}a & b \\\\\\hline\\end{tabular}",
        "\\caption{参数}\\label{tab:params}\\end{table}",
        "见\\ref{tab:params}。",
        "\\section*{参考文献}",
        "\\begin{cumcmrefs}",
        "\\item[{[1]}] 张三. 数学建模. 2020.",
        "\\end{cumcmrefs}",
    ]) + "\n"
    findings = consistency.check(None, tex)
    bad = [item["type"] for item in findings
           if item["type"] in {"citation_undefined", "figure_table_ref_range"}]
    assert not bad, findings
    tex_path = isolated / "fallback.tex"
    tex_path.write_text(tex, encoding="utf-8")
    out = cli(SCRIPTS / "consistency_check.py", tex_path)
    assert "errors: 0" in out, out     # 位置参数传 .tex 自动走 tex 模式

    # 僵尸锁：PID 999999 不存在，status 必须自动清锁后正常返回。
    stale = isolated / "staleproj"
    stale.mkdir()
    (stale / "problem.md").write_text("# 问题\n\n## Q1 甲\n\n## Q2 乙\n\n## Q3 丙\n",
                                      encoding="utf-8")
    (stale / ".cumcm-workflow.lock").write_text("999999\n", encoding="utf-8")
    output = cli(SCRIPTS / "workflow.py", "--root", stale, "init", "--mode", "training")
    assert "Another command is using this project" not in output, output
    assert not (stale / ".cumcm-workflow.lock").exists(), "僵尸锁应被自动清理"
    assert (stale / "workflow-state.json").is_file(), output

    # 版式/字体/渲染三处兜底必须留在文件里（精简 Linux 容器靠它们活）。
    assets = EXAMPLES.parent / "cumcm-paper" / "assets"
    lua = (assets / "layout_lualatex.tex").read_text(encoding="utf-8")
    assert "providecommand{\\makecell}" in lua, "缺 makecell 时必须自带兜底宏"
    plot = (assets / "plot_style.py").read_text(encoding="utf-8")
    assert "folder.rglob(pattern)" in plot, "中文字体必须递归扫描子目录"
    assert "Noto Sans CJK JP" in plot
    render = (assets / "flowchart_templates" / "render_flowchart.py").read_text(encoding="utf-8")
    assert "--no-sandbox" in render and "TimeoutExpired" in render
    print("cross-platform fallbacks (poppler / tex refs / stale lock): ok")


def test_heading_and_caption_style():
    """保留指定的小问章分隔符，并核对图表题、摘要及假设样式。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("paper_style", SCRIPTS / "paper.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = mod.normalize_headings("\\section{五、 问题一: 模型建立与求解}\\label{x}")
    assert "\\section{问题一：模型建立与求解}" in out, out
    cap = mod.style_captions_markdown("表 1  符号表\n\n| a |\n| --- |\n| 1 |\n")
    assert "\\centering\\small\\bfseries 表 1\\hspace{1em}符号表" in cap, cap
    assert "```{=latex}" in cap, cap
    prose = "表 1 给出主要结果。\n\n正文继续。"
    assert mod.style_captions_markdown(prose) == prose, "单空格正文句子不能被当成表题"
    assets = SCRIPTS.parent / "assets"
    ctex = (assets / "layout.tex").read_text(encoding="utf-8")
    assert "aftername={\\hspace{1em}}" in ctex, "一级编号后必须空 1em"
    lua = (assets / "layout_lualatex.tex").read_text(encoding="utf-8")
    assert "{\\thesection、}{1em}" in lua and "、\\hspace{1em}" in lua
    template = (assets / "paper-template.md").read_text(encoding="utf-8")
    assert "**针对问题一，**" in template and "**针对问题二，**" in template
    assert "# 问题一……模型建立与求解" in template and "# 问题一：" not in template
    assumptions = template.split("# 模型假设")[1].split("# 符号说明")[0]
    assumptions = re.sub(r"<!--.*?-->", "", assumptions, flags=re.S)
    assert "**假设一：" in assumptions and "**假设二：" in assumptions, "假设主句要加粗独占段"
    assert "1. ……" not in assumptions and "（1）" not in assumptions, assumptions


def test_continued_footer():
    """跨页三线表：非末页底线下右对齐五号“续下页”，末页仅底线；左右 1.2em 对称留白。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("paper_footer", SCRIPTS / "paper.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    tex = ("\\begin{longtable}[]{@{}lll@{}}\n\\toprule\\noalign{}\n甲 & 乙 & 丙\\\\\n"
           "\\midrule\\noalign{}\n\\endhead\n\\bottomrule\\noalign{}\n\\endlastfoot\n"
           "1 & 2 & 3\\\\\n\\end{longtable}\n")
    out = mod.annotate_tex(tex)
    assert "@{\\hspace{1.2em}\\extracolsep{\\fill}}ccc@{\\hspace{1.2em}}" in out, out
    assert "\\multicolumn{3}{r}{\\small 续下页}\\\\" in out, out
    assert "\\endfoot" in out, out
    lastfoot = out.split("\\endfoot")[1].split("\\endlastfoot")[0]
    assert "续下页" not in lastfoot, "末页底线不许带续下页"
    fixed_width = tex.replace(
        "lll@{}}",
        "\n  >{\\raggedright\\arraybackslash}p{.46\\linewidth}"
        "\n  >{\\raggedright\\arraybackslash}p{.54\\linewidth}@{}}",
    ).replace("甲 & 乙 & 丙", "文件名 & 功能描述").replace("1 & 2 & 3", "solve.py & 求解入口")
    _, appendix_table = mod.annotate_tex(tex + fixed_width).split("\\end{longtable}", 1)
    assert "\\multicolumn{2}{r}{\\small 续下页}" in appendix_table, appendix_table


def test_package_ai_statement():
    """跨行的标准声明可以通过，正文中同样的裸缩写仍会被检查。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("package_statement", SCRIPTS / "package.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sentence = ("本参赛队在竞赛过程中使用了 AI 工具，主要用于代码实现与实验运行、\n"
                "参考文献核查、工作台账整理和论文数值同步，详细使用情况见支撑材料。")
    disclosure = "AI 工具使用声明\n" + sentence + "\n参考文献\n"
    assert mod.scan_text(disclosure, [], paper=True) == []
    assert mod.scan_text(sentence, [], paper=True)
    branded = disclosure.replace("代码实现与实验运行", "使用 OpenAI 协助代码实现")
    assert mod.scan_text(branded, [], paper=True)


def test_ai_and_references(isolated):
    """AI 声明固定模板 + 参考文献五号/1.28 行距/6pt 条距/悬挂缩进/16pt 章距。"""
    folder = isolated / "airef"
    shutil.copytree(EXAMPLES / "optimization", folder,
                    ignore=shutil.ignore_patterns("build", "*.pdf"))
    path = folder / "paper.md"
    text = path.read_text(encoding="utf-8")
    statement = ("本参赛队在竞赛过程中使用了 AI 工具，主要用于代码实现与实验运行、"
                 "参考文献核查、工作台账整理和论文数值同步，详细使用情况见支撑材料。")
    text = text.replace(
        "# AI 工具使用说明\n\n此文为 Codex 生成并运行验证的模拟参考样稿。实际竞赛披露应根据参赛团队的真实记录和当届规定。",
        "本节的方法框架参考了文献 [1] 与文献 [2] 的建模思路，数值口径与文献一致。\n\n"
        "# AI 工具使用声明\n\n" + statement + "\n\n# 参考文献\n\n"
        "[1] 测试作者甲, 测试作者乙. 一个足够长的测试文献标题用于验证悬挂缩进的对齐效果[J]. "
        "测试期刊, 2024, 12(3): 100-110. 这条目特意写得很长，以便在版心宽度内折行，"
        "从而检查续行是否与第一行内容左端齐平，编号是否左对齐于版心左侧。\n"
        "[2] 测试作者丙. 第二条测试文献[M]. 测试出版社, 2023.")
    path.write_text(text, encoding="utf-8")
    cli(SCRIPTS / "paper.py", path, folder / "claims.json", "--out", folder / "build")
    tex = (folder / "build" / "paper.tex").read_text(encoding="utf-8")
    assert "\\section*{AI 工具使用声明}" in tex
    assert "\\vspace{\\dimexpr 10pt-\\parskip\\relax}\\section*{参考文献}" in tex
    assert "\\section{参考文献}" not in tex and "\\section{AI" not in tex
    assert "\\begin{cumcmrefs}" in tex and "\\item[{[1]}]" in tex and "\\item[{[2]}]" in tex
    assets = SCRIPTS.parent / "assets"
    for name in ("layout.tex", "layout_lualatex.tex"):
        layout = (assets / name).read_text(encoding="utf-8")
        assert "\\small\\linespread{1.28}\\selectfont" in layout, name
        assert "\\setlength{\\itemsep}{6pt}" in layout, name
        assert "\\setlength{\\labelsep}{0.8em}" in layout, name
    template = (assets / "paper-template.md").read_text(encoding="utf-8")
    assert statement in template and "# AI 工具使用声明" in template
    import pymupdf
    with pymupdf.open(folder / "build" / "paper.pdf") as doc:
        page = next(doc[i] for i in range(len(doc))
                    if "参考文献" in doc[i].get_text() and "本参赛队" in doc[i].get_text())
        words = page.get_text("words")
        label = next(w for w in words if w[4] == "[1]")
        assert abs(label[0] - 70.9) <= 2.0, ("编号应左对齐版心左侧", label[0])
        lines = [ln for block in page.get_text("dict")["blocks"] if "lines" in block
                 for ln in block["lines"]]
        head = next(ln for ln in lines
                    if any("参考文献" in sp["text"] and sp["size"] > 13
                           for sp in ln["spans"]))
        body_lines = [ln for ln in lines if ln["bbox"][1] > head["bbox"][3]]
        # 编号标签被 pymupdf 单独成行，剔除后取条目内容行：首行与续行左端应齐平。
        content_lines = [ln for ln in body_lines
                         if "".join(sp["text"] for sp in ln["spans"]).strip()
                         not in ("[1]", "[2]")]
        first_x = content_lines[0]["bbox"][0]
        cont_x = content_lines[1]["bbox"][0]
        assert abs(first_x - cont_x) <= 2.0, ("悬挂缩进：续行应齐平首行内容", first_x, cont_x)
        ai_lines = [ln for ln in lines
                    if any("本参赛队" in sp["text"] or "支撑材料" in sp["text"]
                           for sp in ln["spans"])]
        gap = head["bbox"][1] - max(ln["bbox"][3] for ln in ai_lines)
        # 净段前 16pt（6pt beforeskip + 10pt − parskip）；14pt 标题的升降部开销约 3pt，
        # 视觉 bbox 间距实测约 19.3pt，据此校准断言区间。
        assert 18.0 <= gap <= 21.0, ("AI 声明末行与参考文献标题净距应约 16pt", gap)
    print("ai statement + references typography: ok")


def test_generic_citation_gate():
    """问题分析里“沿用文献 [1][2] 的假设—建模—检验思路”套话必须被告警。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("gate_cite", SCRIPTS / "quality_gate.py")
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    dirty = ("# 问题分析\n\n本文沿用文献 [1][2] 的“假设—建模—检验”思路展开。\n\n"
             "# 模型建立\n\n正文。")
    kinds = {item["type"] for item in gate.check(markdown=dirty)}
    assert "analysis_generic_citation" in kinds, kinds
    clean = ("# 问题分析\n\n难点在于容量与功率耦合。\n\n# 模型建立\n\n容量约束见文献 [1]。")
    kinds = {item["type"] for item in gate.check(markdown=clean)}
    assert "analysis_generic_citation" not in kinds, kinds


def test_handwritten_filter(isolated):
    """裸数字扫描：年份/编号/常数/题给设定不误杀，结果数值与百分比必须捕获。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("paper_nums", SCRIPTS / "paper.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    clean = ("2026 年国赛。如图 3 所示，问题 2 中式 (4) 成立；第 5 章见 5.1 节。"
             "题给波长 450 nm，π 取 3.14，重力加速度 9.8。（1）第一条。"
             "误差在 4%–8% 之间，约 5 个时段。一天离散为 144 个 10 分钟时段；"
             "6:00、12:00、18:00 各调整一次；功率上限 5000 kW。")
    assert mod.handwritten_numbers(clean) == [], mod.handwritten_numbers(clean)
    dirty = "总费用 580 元，误差 3.2%，平均耗时 12.5 s，节省 63 元，覆盖率 0.9731。"
    values = {hit["value"].replace(" ", "") for hit in mod.handwritten_numbers(dirty)}
    assert {"580", "3.2%", "12.5", "63", "0.9731"} <= values, values


def test_heading_style_parity():
    """两份版式头的 subsubsection 必须与 subsection 同字号/字色/对齐（12pt 黑体加粗左对齐）。"""
    assets = SCRIPTS.parent / "assets"
    ctex = (assets / "layout.tex").read_text(encoding="utf-8")

    def ctex_format(name):
        match = re.search(r"(?<!sub)" + name + r"=\{.*?format=\{(.*?)\},", ctex, re.S)
        assert match, name
        return match.group(1)

    sub, ssub = ctex_format("subsection"), ctex_format("subsubsection")
    assert sub == ssub, (sub, ssub)
    assert "12" in ssub and "heiti" in ssub and "raggedright" in ssub, ssub
    lua = (assets / "layout_lualatex.tex").read_text(encoding="utf-8")
    sub_line = next(line for line in lua.splitlines()
                    if line.startswith(r"\titleformat{\subsection}"))
    ssub_line = next(line for line in lua.splitlines()
                     if line.startswith(r"\titleformat{\subsubsection}"))
    expected = sub_line.replace(r"\subsection", r"\subsubsection")
    expected = expected.replace(r"\thesubsection", r"\thesubsubsection")
    assert expected == ssub_line, (expected, ssub_line)
    assert "12" in ssub_line and "heiti" in ssub_line and r"\centering" not in ssub_line


def test_lualatex_probe():
    """lualatex_chinese_ready() 直接调用不得崩溃；精简容器兜底分支必须能编译。"""
    import inspect
    sys.path.insert(0, str(SCRIPTS))
    import env_check
    # 函数体内不得再有局部 `from pathlib import Path`（会把 Path 变成局部变量，
    # 导致函数开头 Path(__file__) 抛 UnboundLocalError）。
    source = inspect.getsource(env_check.lualatex_chinese_ready)
    assert "from pathlib" not in source, "local pathlib import reintroduced"
    ready, detail = env_check.lualatex_chinese_ready()
    assert isinstance(ready, bool) and isinstance(detail, str), (ready, detail)

    lua = (SCRIPTS.parent / "assets" / "layout_lualatex.tex").read_text(encoding="utf-8")
    lua_branch = lua.split("\n\\ifcumcmLua\n")[1].split("\n\\else\n")[0]
    assert "cumcmBabelZhSetup" in lua_branch and "babelprovide" in lua, \
        "LuaLaTeX 分支缺少 babel 中文兜底"
    assert r"\ifcumcmTitlesec" in lua, "titlesec 必须条件加载"
    assert "\n\\usepackage{needspace}" not in lua, "needspace 必须条件加载（精简镜像可能没有）"
    assert "babel-chinese.tex" in lua and "babel-chinese.ini" in lua, \
        "babel 中文探测必须覆盖新旧发行版的语言文件名"
    if not shutil.which("lualatex"):
        print("skip lualatex fallback compile: lualatex not installed")
        return
    # 同时抽掉 luatexja、titlesec、needspace，模拟最精简容器：兜底必须出 PDF 且中文真渲染。
    bare = lua.replace("luatexja-fontspec.sty", "nonexistent-luatexja.sty") \
              .replace("titlesec.sty", "nonexistent-titlesec.sty") \
              .replace("needspace.sty", "nonexistent-needspace.sty")
    with TemporaryDirectory(prefix="cumcm-lua-probe-") as temp:
        root = Path(temp)
        (root / "layout.tex").write_text(bare, encoding="utf-8")
        (root / "probe.tex").write_text(
            "\\documentclass[12pt]{article}\\usepackage{geometry}\\input{%s}\n"
            "\\begin{document}中文测试\\section{问题重述}正文汉字。"
            "\\subsection{小问骨架}测试\\subsubsection{三级}测试\\end{document}\n"
            % (root / "layout.tex").as_posix(), encoding="utf-8")
        proc = subprocess.run(["lualatex", "-interaction=nonstopmode", "-halt-on-error",
                               "-no-shell-escape", "probe.tex"],
                              cwd=root, capture_output=True, timeout=240)
        assert proc.returncode == 0 and (root / "probe.pdf").is_file(), \
            (proc.stdout or b"")[-2000:].decode("utf-8", "replace")
        import fitz
        with fitz.open(root / "probe.pdf") as doc:
            text = "".join(page.get_text() for page in doc)
        assert "中文测试" in text and "问题重述" in text, "兜底分支编译过了但中文没渲染"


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


def test_package_minimal(isolated, project):
    """白名单打包：一级目录纯中文、过程稿/日志/调试图/赛题原始数据一律排除、清单摘要。"""
    import zipfile
    folder = isolated / "pkgmin"
    shutil.copytree(project, folder, ignore=shutil.ignore_patterns("__pycache__"))
    (folder / "src").mkdir()
    (folder / "src" / "helper.py").write_text("def assist():\n    return 1\n", encoding="utf-8")
    (folder / "src" / "review.md").write_text("过程审稿稿，不应进包。\n", encoding="utf-8")
    (folder / "src" / "solver_v2.py").write_text("print(2)\n", encoding="utf-8")
    (folder / "src" / ".venv").mkdir()
    (folder / "src" / ".venv" / "site_junk.py").write_text("print(3)\n", encoding="utf-8")
    (folder / "src" / "debug_notes.py").write_text(
        "# TODO: remove\npath = r'C:\\Users\\张三\\data'\n", encoding="utf-8")
    (folder / "results").mkdir()
    (folder / "results" / "summary.json").write_text("{}", encoding="utf-8")
    (folder / "results" / "coverage.md").write_text("过程覆盖表，不应进包。\n", encoding="utf-8")
    (folder / "figures").mkdir()
    (folder / "figures" / "plot_cost.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (folder / "figures" / "_v_debug.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (folder / "figures" / "_scratch.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (folder / "figures" / "roadmap.html").write_text("<html>路线图源文件</html>", encoding="utf-8")
    (folder / "data").mkdir()
    (folder / "data" / "own_survey.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    (folder / "data" / "derived_summary.csv").write_text("k,v\n1,2\n", encoding="utf-8")
    (folder / "data" / "附件1.csv").write_text("赛题原始数据\n", encoding="utf-8")
    (folder / "data" / "Data01_params.csv").write_text("raw,1\n", encoding="utf-8")
    (folder / "logs" / "run-artifacts").mkdir(parents=True)
    (folder / "logs" / "run-artifacts" / "trace.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (folder / "build" / "_tmp.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (folder / "__pycache__").mkdir()
    (folder / "__pycache__" / "junk.pyc").write_bytes(b"\x00")
    (folder / ".DS_Store").write_bytes(b"\x00")
    (folder / "AI工具使用详情.pdf").write_bytes(b"%PDF-1.4\n% disclosure\n%%EOF\n")
    desktop = isolated / "pkgmin-desktop"
    # 桌面目录落在项目内会被过程存档递归自拷，必须直接拒绝。
    cli(SCRIPTS / "package.py", folder, "--desktop", folder / "out",
        expected=2, contains="不能放在项目目录内")
    out = cli(SCRIPTS / "package.py", folder, "--desktop", desktop)
    submit = desktop / "参赛作品"
    assert {p.name for p in submit.iterdir()} == {"参赛论文.pdf", "支撑材料.zip"}
    assert (desktop / "建模过程存档").is_dir()
    with zipfile.ZipFile(submit / "支撑材料.zip") as z:
        names = z.namelist()
    tops = {n.split("/")[0] for n in names if "/" in n}
    assert tops <= {"源程序", "计算结果", "论文图表", "自查数据"}, tops
    for expect in ("源程序/helper.py", "源程序/solve.py", "计算结果/results.json",
                   "计算结果/summary.json", "论文图表/plot_cost.png",
                   "自查数据/own_survey.csv", "自查数据/derived_summary.csv",
                   "AI工具使用详情.pdf"):
        assert expect in names, (expect, names)
    for banned in ("review.md", "coverage", "附件1", "Data01", "roadmap.html",
                   "_v_debug", "_scratch", ".venv", "site_junk",
                   "logs/", "build/", "__pycache__", ".DS_Store", "problem.md"):
        assert not any(banned in n for n in names), (banned, names)
    assert not (desktop / "建模过程存档" / "src" / ".venv").exists(), "虚拟环境不该进过程存档"
    # 清单要能逐项核对：每行带体积，且被排除项连同原因一起交代。
    assert "论文图表/plot_cost.png（" in out, out
    assert "未进包" in out and "roadmap.html" in out and "制图中间文件" in out, out
    assert "Data01_params.csv" in out and "赛题原始附件" in out, out
    report = json.loads((desktop / "建模过程存档" / "提交自检报告.json").read_text(encoding="utf-8"))
    assert sorted(item["name"] for item in report["zip_manifest"]) == sorted(names)
    skipped = {item["name"]: item["reason"] for item in report["zip_skipped"]}
    assert "figures/roadmap.html" in skipped and "制图中间文件" in skipped["figures/roadmap.html"]
    assert "data/Data01_params.csv" in skipped, skipped
    assert "data/derived_summary.csv" not in skipped, skipped
    kinds = {item["type"] for item in report["findings"]}
    assert "debug_residue" in kinds and "local_path" in kinds, kinds
    assert any("solver_v2.py" in item["where"] and item["type"] == "filename"
               for item in report["findings"])
    print("package whitelist + chinese top folders: ok")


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
        test_typesetting_spec()
        test_question_lead_formats()
        test_question_lead_normalization()
        test_assumption_format()
        test_cross_platform_fonts_and_pandoc()
        test_symbol_table_alignment()
        test_layout_audit(isolated)
        test_quality_gate(isolated)
        test_consistency_check(isolated)
        test_quote_normalization()
        test_caption_syntax()
        test_figure_table_range()
        test_bib_and_abstract_purity()
        test_appendix_numbering(isolated)
        test_ai_and_references(isolated)
        test_log_axis()
        test_figure_routing_assets()
        test_dual_key_value_table()
        test_cross_platform_fallbacks(isolated)
        test_hard_gates(isolated)
        test_heading_and_caption_style()
        test_continued_footer()
        test_generic_citation_gate()
        test_handwritten_filter(isolated)
        test_heading_style_parity()
        test_lualatex_probe()
        test_engine_fallback(isolated)
        test_package_minimal(isolated, opt)
        test_package_whitelist(isolated, opt)
        test_package_ai_statement()
        env = json.loads(cli(SCRIPTS / "env_check.py", "--json"))
        backend = next(c for c in env["checks"] if c["name"] == "flowchart_backend")
        assert backend["detail"].startswith(("html", "tikz")), backend
    print("Two papers reproduced; missing materials, infeasibility, changed numbers and overlap verified.")
    print("Abstract overflow, layout audit, quality gate, reference/terminology consistency, "
          "quote pairing, caption syntax, figure/table range, bib/abstract purity, appendix numbering, "
          "AI statement/reference typography, "
          "log-axis formatter, figure routing assets, question lead formats, "
          "scoped question-lead auto-normalization, assumption format, "
          "cross-platform fonts/pandoc-highlight, symbol-table alignment, heading/caption style, "
          "continued-table footer, generic-citation gate, "
          "handwritten-number filter, heading parity, lualatex probe/fallback, flowchart backend, "
          "engine fallback, package whitelist/minimal-zip and AI-disclosure whitelist verified.")


if __name__ == "__main__":
    main()
