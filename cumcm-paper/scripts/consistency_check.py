"""Static checks for references, terminology, symbols and assumption boundaries.

术语表存在时，禁用别名是 error；其余检查是给独立审稿人的非阻塞线索。
可独立运行，也可由 paper.py 在编译与 --check 时调用。
"""

import argparse
import json
from pathlib import Path
import re


CHECK_TYPES = (
    "term_alias", "bibliography_orphan", "citation_undefined",
    "bibliography_sequence", "symbol_unregistered", "assumption_consistency_review",
    "figure_table_ref_range",
)
ERROR_TYPES = {"term_alias", "figure_table_ref_range"}
REF_MD = re.compile(r"^#{1,6}\s*参\s*考\s*文\s*献[^\n]*$", re.M)
REF_TEX = re.compile(r"\\section\*?\{\s*参\s*考\s*文\s*献\s*\}|\\begin\{thebibliography\}")
APPENDIX = "<!-- cumcm:appendix -->"
UNICODE_GREEK = dict(zip(
    "αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΥΦΨΩ",
    ("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi pi rho "
     "sigma tau upsilon phi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon "
     "Phi Psi Omega").split()))
GREEK = (
    "alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|"
    "lambda|mu|nu|xi|pi|varpi|rho|varrho|sigma|varsigma|tau|upsilon|phi|varphi|chi|"
    "psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon|Phi|Psi|Omega"
)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def finding(type_name, note, **extra):
    return dict(type=type_name, severity="error" if type_name in ERROR_TYPES else "warning",
                note=note, **extra)


def line_number(text, position):
    return text.count("\n", 0, position) + 1


def paper_only(text):
    """术语和符号只扫描摘要、正文，不扫附录与参考文献列表。"""
    text = text.split(APPENDIX, 1)[0]
    match = REF_MD.search(text) or REF_TEX.search(text)
    return text[:match.start()] if match else text


def markdown_references(text):
    match = REF_MD.search(text)
    if not match:
        return text, {}
    section = text[match.end():].split(APPENDIX, 1)[0]
    # 遇到下一个同级或更高级标题就结束，避免把附录中的编号误当文献。
    following = re.search(r"^#{1,%d}\s+" % len(match.group(0).split()[0]), section, re.M)
    if following:
        section = section[:following.start()]
    entries = {}
    duplicates = []
    pattern = re.compile(r"^\s*(?:[-*+]\s*)?(?:\[(\d+)\]|(\d+)\s*[.、)])\s*(.+?)\s*$", re.M)
    for item in pattern.finditer(section):
        number = int(item.group(1) or item.group(2))
        if number in entries:
            duplicates.append(number)
        entries[number] = item.group(3)
    if duplicates:
        entries["duplicates"] = sorted(set(duplicates))
    return text[:match.start()], entries


def tex_references(text):
    match = REF_TEX.search(text)
    if not match:
        return text, {}, {}
    tail = text[match.end():]
    end = re.search(r"\\end\{thebibliography\}|\\section\*?\{", tail)
    section = tail[:end.start()] if end else tail
    entries = {}
    keys = {}
    explicit = []
    pattern = re.compile(r"\\bibitem(?:\[(\d+)\])?\{([^}]+)\}")
    for index, item in enumerate(pattern.finditer(section), 1):
        number = int(item.group(1)) if item.group(1) else index
        entries[number] = item.group(2)
        keys[item.group(2)] = number
        if item.group(1):
            explicit.append(number)
    if not entries:
        # 直通 tex 可能用 cumcmrefs（\item[{[1]}] 内容）或纯文本“[1] 内容”排参考文献，
        # 不认这两种写法会把整篇引用误报成 citation_undefined。
        alt = re.compile(r"(?:\\item\s*\[\s*\{?\[(\d+)\]\}?\s*\]|^\s*\[(\d+)\]\s+)(.*)$", re.M)
        for item in alt.finditer(section):
            number = int(item.group(1) or item.group(2))
            entries[number] = item.group(3).strip()[:120]
    return text[:match.start()], entries, {"keys": keys, "explicit": explicit}


def numeric_citations(text):
    cited = set()
    pattern = re.compile(r"(?<!!)\[(\d+(?:\s*[,，;；\-–—]\s*\d+)*)\](?!\()")
    for match in pattern.finditer(text):
        value = match.group(1)
        # 大数方括号通常是区间/参数数组（如 [1200, 10800]），不是文献引用。
        # 常规参考文献编号远小于 200；越界检查聚焦 [4] 引用三条文献这类错误。
        raw_numbers = [int(item) for item in re.findall(r"\d+", value)]
        if raw_numbers and max(raw_numbers) > 200:
            continue
        for part in re.split(r"[,，;；]", value):
            bounds = re.split(r"[\-–—]", part)
            try:
                numbers = [int(item.strip()) for item in bounds]
            except ValueError:
                continue
            if len(numbers) == 1:
                cited.add(numbers[0])
            elif len(numbers) == 2 and 0 <= numbers[1] - numbers[0] <= 200:
                cited.update(range(numbers[0], numbers[1] + 1))
    return cited


def reference_check(markdown, tex):
    """正文引用与文末列表双向核对；兼容数字列表和 BibTeX 风格的 bibitem。"""
    if markdown is not None:
        body, entries = markdown_references(markdown)
        duplicates = entries.pop("duplicates", [])
        cited = numeric_citations(body)
        numbers = set(entries)
        findings = []
    else:
        body, entries, meta = tex_references(tex or "")
        duplicates = []
        cited_numbers = numeric_citations(body)
        cited_keys = set()
        for group in re.findall(r"\\(?:cite|citep|citet)(?:\[[^\]]*\])?\{([^}]+)\}", body):
            cited_keys.update(key.strip() for key in group.split(",") if key.strip())
        numbers = set(entries)
        unknown_keys = sorted(cited_keys - set(meta["keys"]))
        cited = set(cited_numbers)
        cited.update(meta["keys"][key] for key in cited_keys if key in meta["keys"])
        findings = []
        if unknown_keys:
            findings.append(finding(
                "citation_undefined", "正文 \\cite 使用了文末不存在的键：" + ", ".join(unknown_keys),
                citations=unknown_keys))
    if not entries and not cited:
        return findings
    undefined = sorted(cited - numbers)
    orphans = sorted(numbers - cited)
    if undefined:
        findings.append(finding(
            "citation_undefined", "正文引用编号在参考文献列表中不存在或越界：" +
            ", ".join(map(str, undefined)), citations=undefined))
    if orphans:
        findings.append(finding(
            "bibliography_orphan", "文末文献未在正文实际引用，禁止凑数：" +
            ", ".join(map(str, orphans)), references=orphans))
    ordered = sorted(numbers)
    if duplicates or (ordered and ordered != list(range(1, len(ordered) + 1))):
        findings.append(finding(
            "bibliography_sequence", "参考文献编号必须唯一并从 1 连续编号，无重号、断号。",
            references=ordered, duplicates=duplicates))
    return findings


def terminology_check(text, glossary_path):
    if glossary_path is None:
        return []
    data = read_json(glossary_path)
    terms = data.get("terms") if isinstance(data, dict) else data
    if not isinstance(terms, list):
        raise ValueError("glossary.json must contain a terms list")
    body = paper_only(text)
    findings = []
    for term in terms:
        standard = str(term.get("standard", "")).strip()
        aliases = term.get("forbidden_aliases", [])
        if not standard or not isinstance(aliases, list):
            raise ValueError("Each glossary term needs standard and forbidden_aliases")
        for alias in aliases:
            alias = str(alias).strip()
            if not alias or alias == standard:
                continue
            lines = [line_number(body, match.start())
                     for match in re.finditer(re.escape(alias), body)]
            if lines:
                findings.append(finding(
                    "term_alias", f"第 {', '.join(map(str, lines))} 行使用禁用别名“{alias}”；"
                    f"全篇统一为“{standard}”。", standard=standard, alias=alias, lines=lines))
    return findings


def math_spans(text):
    """只取数学环境，避免把英文正文里的普通字母当成变量。"""
    spans = []
    patterns = (
        r"\$\$(.*?)\$\$", r"(?<!\$)\$([^$\n]+)\$(?!\$)",
        r"\\\((.*?)\\\)", r"\\\[(.*?)\\\]",
        r"\\begin\{(?:equation|align|gather|multline|eqnarray)\*?\}(.*?)"
        r"\\end\{(?:equation|align|gather|multline|eqnarray)\*?\}",
    )
    for pattern in patterns:
        spans.extend(re.findall(pattern, text, re.S))
    return spans


def symbol_tokens(text):
    """变量按底名归一：x_i 与 x_t 都登记为 x，希腊字母保留反斜杠名。"""
    tokens = set(re.findall(r"\\(" + GREEK + r")(?![A-Za-z])", text))
    tokens.update(re.findall(
        r"(?<![\\A-Za-z])([A-Za-z])(?![A-Za-z])(?:_\{?[A-Za-z0-9,+\-]+\}?)?", text))
    tokens.update(UNICODE_GREEK[char] for char in text if char in UNICODE_GREEK)
    return tokens


def registered_symbols(path):
    return registered_symbols_text(Path(path).read_text(encoding="utf-8-sig"))


def registered_symbols_text(text):
    registered = set()
    for span in math_spans(text):
        registered.update(symbol_tokens(span))
    # 也兼容 symbols.md 的简写：“y 启用变量”、Unicode 希腊字母或表格中的 E[k]/buy[t]。
    for line in text.splitlines():
        plain = line.strip().strip("|").strip()
        plain = re.sub(r"^\d+\s*\|\s*", "", plain)
        first_cell = plain.split("|", 1)[0].strip()
        registered.update(UNICODE_GREEK[char] for char in first_cell if char in UNICODE_GREEK)
        for item in re.finditer(r"\b([A-Za-z][A-Za-z0-9]*)\[([^\]]+)\]", first_cell):
            registered.add(item.group(1))
            registered.update(re.findall(r"(?<![A-Za-z])[A-Za-z](?![A-Za-z])", item.group(2)))
        match = re.match(r"([A-Za-z][A-Za-z0-9]*|\\(?:" + GREEK + r"))(?=\s|\||$|\[)", plain)
        if match:
            registered.add(match.group(1).lstrip("\\"))
    return registered


def symbol_check(text, symbols_path, minimum=3, symbols_text=None):
    if symbols_path is None and symbols_text is None:
        return []
    registered = (registered_symbols(symbols_path) if symbols_path is not None
                  else registered_symbols_text(symbols_text))
    counts = {}
    for span in math_spans(paper_only(text)):
        for token in symbol_tokens(span):
            counts[token] = counts.get(token, 0) + 1
    missing = {token: count for token, count in counts.items()
               if count >= minimum and token not in registered}
    if not missing:
        return []
    ordered = dict(sorted(missing.items(), key=lambda item: (-item[1], item[0])))
    return [finding(
        "symbol_unregistered",
        "以下高频数学符号未在符号表登记（symbols.md 或 model_plan/paper 对应章节，按底名归并）：" +
        "、".join(f"{name}（{count} 次）" for name, count in ordered.items()),
        symbols=ordered)]


CN_NUMERALS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
               "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def _assumption_number(token):
    """把“一 / 十二 / 1 / 01”统一成整数；认不出返回 None。"""
    token = (token or "").strip()
    if token.isdigit():
        return int(token)
    if not token:
        return None
    total = section = number = 0
    for char in token:
        if char in CN_NUMERALS:
            number = CN_NUMERALS[char]
        elif char == "十":
            section += (number or 1) * 10
            number = 0
        elif char == "百":
            section = (section + number) * 100
            number = 0
        else:
            return None
    return section + number


def _cn_label(number):
    """把编号还原成论文里的中文数字写法（1→一，12→十二），提示语才对得上正文。"""
    digits = "零一二三四五六七八九"
    if 1 <= number <= 9:
        return digits[number]
    if 10 <= number < 20:
        return "十" + (digits[number - 10] if number > 10 else "")
    if 20 <= number < 100:
        return digits[number // 10] + "十" + (digits[number % 10] if number % 10 else "")
    return str(number)


def assumption_labels(text, with_list=True):
    """列出假设编号，统一成“假设N”/“AN”，兼容中文数字与阿拉伯数字多种写法。

    论文按“假设一：核心假设一句话概括。”分段写，旧稿可能是 `1. ` 列表或 `A1` 标记；
    三套写法都要能对上，否则评价章的逐条复核会静默漏检。
    """
    labels = {}
    text = text or ""
    for token in re.findall(r"\bA\s?(\d+)\b", text):
        labels.setdefault("A" + str(int(token)), "A" + str(int(token)))
    # 中文数字与阿拉伯数字的“假设X”：“假设一：”“假设 1”都算；冒号可有可无。
    for token in re.findall(r"假设[ \t]*([一二三四五六七八九十百零〇\d]+)", text):
        number = _assumption_number(token)
        if not number:
            continue
        labels.setdefault("假设" + str(number), "假设" + _cn_label(number))
    # 兼容旧稿的有序列表写法：`1. 假设内容` / `2、假设内容`；点号后必须有空白，
    # 否则“1.5 倍”会被误当成第 1 条。
    if with_list:
        for number in re.findall(r"^[ \t]*(\d+)(?:\.(?=[ \t])|[、)])[ \t]*\S", text, re.M):
            if int(number):
                labels.setdefault("假设" + str(int(number)), "假设" + _cn_label(int(number)))
    return labels


def assumption_check(text, assumptions_path, assumptions_text=None):
    if assumptions_path is None and assumptions_text is None:
        return []
    assumptions = (Path(assumptions_path).read_text(encoding="utf-8-sig")
                   if assumptions_path is not None else assumptions_text)
    ids = assumption_labels(assumptions)
    if not ids:
        return []
    body = paper_only(text)
    match = re.search(r"(?:^#{1,6}\s*[^\n]*(?:模型(?:的)?评价|局限)[^\n]*$|"
                      r"\\section\*?\{[^}]*(?:模型(?:的)?评价|局限)[^}]*\})", body, re.M)
    evaluation = body[match.start():] if match else ""
    # 评价章可以用“假设一 / 假设 1 / A1”任一写法回指，全部按规范编号比对。
    covered = set(assumption_labels(evaluation, with_list=False))
    missing = sorted(label for key, label in ids.items() if key not in covered)
    if not missing:
        return []
    return [finding(
        "assumption_consistency_review",
        "请在模型评价/局限性中核查这些假设是否被后文违背，并对应失效实验说明边界：" +
        "、".join(missing), assumptions=missing)]


def figure_table_check(markdown, tex):
    """图表引用编号越界/跳号硬检查：引用表 13 但全篇只有 12 张表，直接阻塞交付。"""
    text = markdown if markdown is not None else tex
    if not text:
        return []
    body = paper_only(text)
    refs = {"图": set(), "表": set()}
    for kind, number in re.findall(r"(图|表)\s*(\d+)", body):
        refs[kind].add(int(number))
    if tex:
        # 直通 tex 可能是 \begin{table}+\begin{tabular}，也可能只有 longtable / tabularx；
        # 取两组计数的较大值，既认得齐全也不会把嵌套的两层重复计数。
        table_floats = len(re.findall(r"\\begin\{table\}|\\begin\{longtable\}", tex))
        table_envs = len(re.findall(r"\\begin\{tabularx\}", tex))
        counts = {"表": max(table_floats, table_envs),
                  "图": len(re.findall(r"\\includegraphics", tex))}
    else:
        counts = {"表": len(re.findall(r"^\s*表\s*\d+", body, re.M)),
                  "图": len(re.findall(r"!\[", body))}
    findings = []
    for kind in ("图", "表"):
        over = sorted(number for number in refs[kind] if number > counts[kind])
        if over:
            findings.append(finding(
                "figure_table_ref_range",
                f"正文引用{kind} " + "、".join(map(str, over)) +
                f" 越界：全篇实际只有 {counts[kind]} 张{kind}。修正引用或补齐图表，禁止带错交付。",
                kind=kind, over=over, actual=counts[kind]))
    if markdown is not None:
        for kind, pattern in (("表", r"^\s*表\s*(\d+)"), ("图", r"!\[\s*图\s*(\d+)")):
            numbers = sorted({int(item) for item in re.findall(pattern, body, re.M)})
            if numbers and numbers != list(range(1, len(numbers) + 1)):
                findings.append(finding(
                    "figure_table_ref_range",
                    f"{kind}题编号跳号或重号：实际序列 {numbers}，必须从 1 连续编号。",
                    kind=kind, sequence=numbers))
    return findings


def check(markdown=None, tex=None, glossary=None, symbols=None, assumptions=None,
          min_symbol_count=3, symbols_text=None, assumptions_text=None):
    if markdown is None and tex is None:
        raise ValueError("Provide markdown or tex")
    text = markdown if markdown is not None else tex
    findings = []
    findings.extend(reference_check(markdown, tex))
    findings.extend(terminology_check(text, glossary))
    findings.extend(symbol_check(text, symbols, min_symbol_count, symbols_text))
    findings.extend(assumption_check(text, assumptions, assumptions_text))
    findings.extend(figure_table_check(markdown, tex))
    return findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("markdown", nargs="?", type=Path)
    parser.add_argument("--tex", type=Path)
    parser.add_argument("--glossary", type=Path)
    parser.add_argument("--symbols", type=Path)
    parser.add_argument("--assumptions", type=Path)
    parser.add_argument("--min-symbol-count", type=int, default=3)
    parser.add_argument("--json", dest="json_path", type=Path)
    parser.add_argument("--strict", action="store_true", help="任何提示都返回非零；默认仅术语别名报错")
    args = parser.parse_args()
    try:
        markdown_path, tex_path = args.markdown, args.tex
        # 位置参数直接传 build/paper.tex 时自动按 tex 模式走，避免误走 Markdown 分支。
        if markdown_path is not None and tex_path is None and markdown_path.suffix.lower() == ".tex":
            markdown_path, tex_path = None, markdown_path
        markdown = markdown_path.read_text(encoding="utf-8-sig") if markdown_path else None
        tex = tex_path.read_text(encoding="utf-8-sig") if tex_path else None
        findings = check(markdown, tex, args.glossary, args.symbols, args.assumptions,
                         args.min_symbol_count)
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        parser.exit(2, f"{exc}\n")
    for item in findings:
        print(f"[{item['severity'].upper()}] {item['type']}: {item['note']}")
    report = {"count": len(findings),
              "errors": sum(item["severity"] == "error" for item in findings),
              "findings": findings}
    if args.json_path:
        args.json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")
    print(f"Consistency findings: {len(findings)}; errors: {report['errors']}.")
    if report["errors"] or (args.strict and findings):
        parser.exit(1)


if __name__ == "__main__":
    main()
