"""正文内容质量门禁：把"分析要深、图表要讲"从形容词变成可拦截的检查。

七条检查（全部只报警、不判失败，由人工决定是否回修）：

1. ``empty_claim_words``：出现"显著提升 / 大幅改善 / 极具鲁棒性 / 完美解决 /
   不言而喻 / 显而易见 / 综上所述"却同一段没有任何 ``{{claim:`` 绑定时报警——
   这类句子几乎必然是空话，要么补数字，要么删。
2. ``formula_wall``：连续三个及以上公式块之间几乎没有中文过渡（每个间隔的
   汉字少于 15 个），读者会被公式砸懵。
3. ``figure_no_discussion``：正文引用"图 X / 表 X"的自然段不足 100 字，
   说明只贴图不讲机理，缺"数据锚点 → 机理归因 → 决策启示"三层解读。
4. ``analysis_has_formula``："问题分析"章里出现了独立公式——这一章只讲
   思路与难点，公式一律留到模型建立。
5. ``abstract_contamination``：摘要出现赛事名、赛题年份或源码文件名
   （README 式开头），摘要只写问题、模型、方法与绑定结果。
6. ``bib_inline_comment``：参考文献条目末尾挂括号自述（"（本文借鉴……）"），
   文献对话必须写在正文引用处，文末只留标准著录信息。
7. ``analysis_generic_citation``：问题分析/总体思路里"沿用文献 [1][2] 的
   '假设—建模—检验'思路"这类引通识教材凑数的套话。

命令行：

    python quality_gate.py paper.md --tex build/paper.tex --json build/quality-gate.json

也给 ``paper.py`` 直接调用：``quality_gate.check(markdown_text, tex_text)``。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime

EMPTY_WORDS = ("显著提升", "大幅改善", "极具鲁棒性", "完美解决", "不言而喻",
               "显而易见", "综上所述")

CJK = re.compile(r"[\u4e00-\u9fff]")

# 检查的 type 名；paper.py 用它在 --check 时替换旧结果而不是重复追加。
GATE_TYPES = ("empty_claim_words", "formula_wall", "figure_no_discussion",
              "analysis_has_formula", "abstract_contamination", "bib_inline_comment",
              "analysis_generic_citation", "thousand_separator_mixed", "table_missing_unit")

BODY_MARK = "<!-- cumcm:body -->"
# 摘要纯净度：赛事名/赛题年份/源码文件名都不该出现在摘要里。
CONTEST_NAME = re.compile(
    r"高教社杯|全国大学生数学建模|数学建模竞赛|CUMCM|亚太赛|APMCM|"
    r"美国大学生数学建模|MCM/ICM|美赛")
# “subject to”英文裸写 + 连续堆公式：中文论文里最典型的“公式墙”。
SUBJECT_TO = re.compile(r"subject\s+to|s\.t\.(?!\w)", re.I)
MD_MATH = re.compile(r"\$\$.*?\$\$", re.S)
# 千分位：空格分组（12 000）与逗号分组（12,000）不得混用。
THOUSAND_SPACE = re.compile(r"(?<![\d.])\d{1,3}(?:[ \u00a0\u2009]\d{3})+(?![\d])")
THOUSAND_COMMA = re.compile(r"(?<![\d.])\d{1,3}(?:,\d{3})+(?![\d])")
# 单位线索：表头或表题至少出现一个，否则视为“结果表没写单位”。
UNIT_HINT = re.compile(
    r"kW|kWh|MW|MWh|kVA|MPa|℃|%|元|万元|亿元|小时|分钟|秒|天|周|月|年|"
    r"km|kg|吨|米|千米|箱|次|组|台|件|人|个|单位|量纲|h\b|s\b|m/s|m2|m³")
CONTEST_YEAR = re.compile(r"(?:19|20)\d{2}\s*年[^。\n]{0,24}(?:竞赛|国赛|杯|赛题|[A-E]\s*题)")
# 表内出现「像数值的内容」才把这张表当结果表要求单位；纯定性表（方案对比、符号说明）跳过。
NUMERIC_CELL = re.compile(r"(?<![\d.])\d+(?:\.\d+)?(?![\d.])")
SOURCE_FILE = re.compile(r"[\w./\\-]+\.(?:py|ipynb|json|csv|tex|md)\b")
# 参考文献条目末尾的括号自述（文献对话必须写在正文引用处）。
BIB_ENTRY = re.compile(r"^\s*(?:\[\d+\]|\d+\s*[.、)])\s*\S")
BIB_COMMENT = re.compile(r"[（(](?:本文|参考|自助法|用于|借鉴)[^（）()]*[）)]\s*$")
REF_HEADING = re.compile(r"^#{1,6}\s*参\s*考\s*文\s*献[^\n]*$", re.M)
# 问题分析/总体思路里引通识教材凑数的套话（“沿用文献 [1][2] 的……思路”）。
GENERIC_CITE_TEXTBOOK = re.compile(
    r"(?:沿用|借鉴|参考|遵循|采用|依照)[^。\n]{0,24}(?:文献|教材|资料)\s*(?:\[\d+\][\s,，]*)+"
    r"[^。\n]{0,30}(?:思路|框架|范式|流程|模式|套路)")
GENERIC_CITE_PIPELINE = re.compile(r"假设[—\-－]建模[—\-－]检验")

# tex 里的独立公式环境（行间公式）。
DISPLAY_MATH = re.compile(
    r"\\begin\{(?:equation|align|gather|multline|eqnarray)\*?\}.*?"
    r"\\end\{(?:equation|align|gather|multline|eqnarray)\*?\}"
    r"|\\\[.*?\\\]",
    re.S,
)

FENCE = re.compile(r"```.*?```", re.S)
CAPTION = re.compile(r"^\s*[*:]?\s*(图|表)\s*\d+[\s\u3000]{1,}\S")
FIGURE_REF = re.compile(r"(图|表)\s*\d+")
# 只有“如图 X 所示 / 由表 X 可见”这类带解读动作的句子才算在讲图；
# 单纯的“见表 X”是索引，不该被当成缺解读。
DISCUSSION_CUE = re.compile(
    r"(?:如|由|从|见)?(?:图|表)\s*\d+\s*(?:所示|可见|显示|给出|反映|对比|说明|中)"
    r"|如(?:图|表)\s*\d+"
    r"|(?:由|从)(?:图|表)\s*\d+")
MD_HEADING = re.compile(r"^(#{1,6})\s*(.+?)\s*$", re.M)


def _cjk_count(text):
    return len(CJK.findall(text or ""))


def _paragraphs(markdown):
    """按空行切段，去掉代码块与标题行，返回 (段落文本, 行号) 列表。"""
    text = FENCE.sub(lambda m: "\n" * m.group(0).count("\n"), markdown)
    blocks, start = [], 0
    for chunk in re.split(r"\n\s*\n", text):
        line = text.count("\n", 0, start) + 1
        stripped = chunk.strip()
        if stripped and not stripped.startswith("#") and not stripped.startswith("|"):
            blocks.append((stripped, line))
        start += len(chunk) + 1
    return blocks


def check_empty_words(markdown, limit=4):
    hits = []
    for block, line in _paragraphs(markdown):
        words = [word for word in EMPTY_WORDS if word in block]
        if not words:
            continue
        if "{{claim:" in block:
            continue
        hits.append({"line": line, "words": words, "excerpt": block[:48]})
        if len(hits) >= limit:
            break
    if not hits:
        return []
    return [{"type": "empty_claim_words", "examples": hits,
             "note": "这些句子带绝对化判断却没有绑定数字：改成 {{claim:id}} 绑定的事实，"
                     "或整句删掉。空话比缺一句话更伤评分。"}]


def check_formula_wall(tex, min_cjk=15):
    spans = [(m.start(), m.end()) for m in DISPLAY_MATH.finditer(tex)]
    walls = []
    for index in range(len(spans) - 2):
        first, second, third = spans[index], spans[index + 1], spans[index + 2]
        gap_a = tex[first[1]:second[0]]
        gap_b = tex[second[1]:third[0]]
        if _cjk_count(gap_a) < min_cjk and _cjk_count(gap_b) < min_cjk:
            walls.append({"after": tex[first[1]:first[1] + 40].strip()[:40],
                          "equations": 3})
            break
    if not walls:
        return []
    return [{"type": "formula_wall", "examples": walls,
             "note": "连续三个公式之间几乎没有中文过渡：每个编号公式前补一句"
                     "“由……可得”的物理或逻辑引入，公式后补符号含义与量纲。"}]


def check_figure_discussion(markdown, min_chars=100, limit=4):
    hits = []
    for block, line in _paragraphs(markdown):
        if CAPTION.match(block):
            # 图题/表题本身不是解读段落。
            continue
        refs = FIGURE_REF.findall(block)
        if not refs or not DISCUSSION_CUE.search(block):
            continue
        chars = _cjk_count(block)
        if chars < min_chars:
            hits.append({"line": line, "chars": chars, "refs": sorted(set(refs)),
                         "excerpt": block[:48]})
            if len(hits) >= limit:
                break
    if not hits:
        return []
    return [{"type": "figure_no_discussion", "examples": hits,
             "note": "引用图/表的段落不足 100 字：按“数据锚点（绑定最值/拐点/降幅）"
                     "→ 机理归因 → 决策启示”三句写完，别只写“如图所示”。"}]


def check_analysis_formula(markdown):
    headings = list(MD_HEADING.finditer(markdown))
    for index, match in enumerate(headings):
        title = match.group(2)
        if "问题分析" not in title or match.group(1) != "#":
            continue
        end = headings[index + 1].start() if index + 1 < len(headings) else len(markdown)
        block = markdown[match.end():end]
        if DISPLAY_MATH.search(block) or "$$" in block:
            return [{"type": "analysis_has_formula", "section": title,
                     "note": "“问题分析”章里出现了独立公式：这一章只写问题本质、"
                             "难点与转化思路，公式留到“模型建立”，否则等于把推导抄两遍。"}]
        return []
    return []


def check_abstract_purity(markdown):
    """摘要防 README 化：赛事名、赛题年份、源码文件名一律不许进摘要。"""
    if BODY_MARK not in markdown:
        return []  # 没有正文标记的片段稿无法定位摘要，跳过而不是误伤全文。
    abstract = markdown.split(BODY_MARK, 1)[0]
    abstract = FENCE.sub("", abstract)
    hits = []
    for pattern, kind in ((CONTEST_NAME, "赛事名"), (CONTEST_YEAR, "赛题年份"),
                          (SOURCE_FILE, "源码文件名")):
        for match in pattern.finditer(abstract):
            start = max(0, match.start() - 12)
            hits.append({"kind": kind, "excerpt": abstract[start:match.end() + 12].strip()})
    if not hits:
        return []
    return [{"type": "abstract_contamination", "examples": hits[:6],
             "note": "摘要出现赛事名/赛题年份/源码文件名：摘要只写问题、模型、方法与绑定结果，"
                     "“本文以 2026 年……赛 X 题为背景”与 src/xxx.py 这类内容一律删掉。"}]


def check_bib_comments(markdown):
    """文末书目只留标准著录信息；括号自述（本文借鉴……）必须移到正文引用处。"""
    match = REF_HEADING.search(markdown)
    if not match:
        return []
    section = markdown[match.end():].split(BODY_MARK, 1)[0]
    following = re.search(r"^#{1,6}\s+", section, re.M)
    if following:
        section = section[:following.start()]
    hits = []
    for line in section.splitlines():
        if BIB_ENTRY.match(line) and BIB_COMMENT.search(line):
            hits.append(line.strip()[:60])
    if not hits:
        return []
    return [{"type": "bib_inline_comment", "examples": hits[:5],
             "note": "参考文献条目末尾挂了括号自述：文献对话（借鉴了什么/差异在哪）必须写在"
                     "正文引用处，文末列表只保留标准著录信息。"}]


def check_analysis_generic_citation(markdown):
    """问题分析/总体思路禁止靠引通识教材凑数：引用只落在具体事实/算法/方法处。"""
    headings = list(re.finditer(r"^(#{1,6})[ \t]+(.+?)[ \t]*$", markdown, re.M))
    hits = []
    for index, match in enumerate(headings):
        if not re.search(r"问题分析|总体思路", match.group(2)):
            continue
        level = len(match.group(1))
        end = next((item.start() for item in headings[index + 1:]
                    if len(item.group(1)) <= level), len(markdown))
        section = markdown[match.end():end]
        for pattern in (GENERIC_CITE_TEXTBOOK, GENERIC_CITE_PIPELINE):
            hits.extend(hit.group(0)[:50] for hit in pattern.finditer(section))
    if not hits:
        return []
    return [{"type": "analysis_generic_citation", "examples": hits[:5],
             "note": "问题分析/总体思路里引通识教材凑数：删掉“沿用文献 [1][2] 的"
                     "‘假设—建模—检验’思路”这类套话；文献引用只落在具体领域事实、"
                     "算法原型或统计方法首次出现处。"}]


def check_subject_to_wall(text, markdown=False, min_cjk=15):
    """“subject to”英文裸写后连堆 ≥4 个公式、中间几乎没有中文：公式墙的变体。"""
    pattern = MD_MATH if markdown else DISPLAY_MATH
    for hit in SUBJECT_TO.finditer(text):
        window = text[hit.start():hit.start() + 1800]
        equations = list(pattern.finditer(window))
        if len(equations) < 4:
            continue
        loose = sum(1 for left, right in zip(equations, equations[1:])
                    if _cjk_count(window[left.end():right.start()]) < min_cjk)
        if loose >= 3:
            return [{"type": "formula_wall",
                     "examples": [{"kind": "subject_to",
                                   "after": window[:48].replace("\n", " ").strip(),
                                   "equations": len(equations)}],
                     "note": "“subject to”英文裸写后连堆 4 个以上公式、中间没有中文过渡："
                             "改成“约束条件为”“在……约束下”，每个约束前一句中文说明它管什么，"
                             "并给符号含义与量纲。"}]
    return []


def check_thousand_separators(text):
    """千分位空格（12 000）与逗号（12,000）混用：全篇只留一种，比赛稿默认空格分组。"""
    spaced = THOUSAND_SPACE.findall(text or "")
    comma = THOUSAND_COMMA.findall(text or "")
    if not spaced or not comma:
        return []
    return [{"type": "thousand_separator_mixed",
             "examples": {"space": spaced[:3], "comma": comma[:3]},
             "note": "千分位混用：同一篇里既有“12 000”又有“12,000”。正文与表格统一用空格分组"
                     "（中文论文惯例），数字绑定与 Excel 交付值保持一致。"}]


def _table_units_hits(markdown):
    """逐张 Markdown 表检查表头/表题是否给单位；返回缺单位的表（表头摘要 + 行号）。"""
    lines = markdown.splitlines()
    hits = []
    index = 0
    while index < len(lines):
        if not lines[index].strip().startswith("|"):
            index += 1
            continue
        start = index
        block = []
        while index < len(lines) and lines[index].strip().startswith("|"):
            block.append(lines[index].strip())
            index += 1
        header = block[0] if block else ""
        if set(header.replace("|", "").replace("-", "").strip()) <= set(": "):
            continue                      # 纯分隔行，不是表头
        caption = ""
        for back in range(start - 1, max(-1, start - 4), -1):
            if lines[back].strip():
                caption = lines[back].strip()
                break
        if UNIT_HINT.search(header) or UNIT_HINT.search(caption):
            continue
        data = " ".join(block[1:])
        if not NUMERIC_CELL.search(data):
            continue                      # 纯定性表（方案对比、符号说明）不要求单位
        hits.append({"line": start + 1, "header": header[:60], "caption": caption[:40]})
    return hits


def _table_units_hits_tex(tex):
    r"""tex 直通：longtable / tabularx 的表头行（\toprule 与 \midrule 之间）查单位。"""
    hits = []
    for block in re.findall(r"\\toprule(.*?)\\midrule", tex, re.S):
        header = block.replace("\\noalign{}", "").strip()
        if "&" not in header:
            continue                      # 没成形表头（\noalign 之类），不猜
        if UNIT_HINT.search(header):
            continue
        hits.append({"header": header.strip()[:60]})
    return hits


def check_table_units(markdown=None, tex=None, limit=4):
    """正文结果表必须给单位：表头和表题都没有单位时提示补上。

    markdown 与 tex 是同一篇的两种形态，**只查一遍**：md 模式看源稿，
    只有直通 tex（没有 md）时才退回解析 longtable，否则 tex 里的
    `\\noalign{}` 之类排版噪声会被当成表头，造成重复误报。
    """
    if markdown:
        hits = _table_units_hits(markdown)
    elif tex:
        hits = _table_units_hits_tex(tex)
    else:
        hits = []
    if not hits:
        return []
    return [{"type": "table_missing_unit", "examples": hits[:limit],
             "note": "表格表头与表题都没有单位：结果表一律在表头写“功率（kW）”“电量（kWh）”"
                     "这样的单位，或单独留“单位”列；坐标轴同理。"}]


def check(markdown=None, tex=None, min_discussion=100, min_gap_cjk=15):
    """跑全部检查，返回 paper.py 风格的 warning 列表。"""
    findings = []
    if markdown:
        findings += check_empty_words(markdown)
        findings += check_analysis_formula(markdown)
        findings += check_figure_discussion(markdown, min_chars=min_discussion)
        findings += check_abstract_purity(markdown)
        findings += check_bib_comments(markdown)
        findings += check_analysis_generic_citation(markdown)
        findings += check_subject_to_wall(markdown, markdown=True, min_cjk=min_gap_cjk)
        findings += check_thousand_separators(markdown)
        findings += check_table_units(markdown, tex)
    if tex:
        findings += check_formula_wall(tex, min_cjk=min_gap_cjk)
        findings += check_thousand_separators(tex)
        if not markdown:
            findings += check_subject_to_wall(tex, markdown=False, min_cjk=min_gap_cjk)
            findings += check_table_units(None, tex)
    elif markdown:
        # 只有 markdown 时（单元测试、早期草稿）也检查公式墙。
        findings += check_formula_wall(markdown, min_cjk=min_gap_cjk)
    return findings


def main(argv=None):
    parser = argparse.ArgumentParser(description="正文内容质量门禁")
    parser.add_argument("markdown", nargs="?", help="paper.md（可省略，只查 tex）")
    parser.add_argument("--tex", help="编译产出的 paper.tex，用于公式与图表检查")
    parser.add_argument("--json", dest="json_path", help="把结果写成 JSON 报告")
    parser.add_argument("--strict", action="store_true", help="有告警时以退出码 1 结束")
    parser.add_argument("--min-discussion", type=int, default=100)
    args = parser.parse_args(argv)

    md_text = open(args.markdown, encoding="utf-8").read() if args.markdown else None
    tex_text = open(args.tex, encoding="utf-8").read() if args.tex else None

    findings = check(md_text, tex_text, min_discussion=args.min_discussion)
    for item in findings:
        print(f"[WARN] {item['type']}: {item['note']}")
    if args.json_path:
        payload = {"generated_at": datetime.now().isoformat(timespec="seconds"),
                   "findings": findings, "count": len(findings)}
        with open(args.json_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    if not findings:
        print("quality gate: clean")
    return 1 if (args.strict and findings) else 0


if __name__ == "__main__":
    sys.exit(main())
