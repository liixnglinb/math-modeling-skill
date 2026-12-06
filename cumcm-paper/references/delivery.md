# 论文与复现交付

交付题面及输入来源、实际使用的代码和依赖、关键结果、可编辑论文、成品 PDF 和审稿报告。原始文件保留原样。附录说明各文件的用途及运行顺序，正式参赛附录与支撑包按 [当届规则](contest-rules.md) 准备。

先依据逐问覆盖和验证报告写正文，再写摘要。按问给方法、关键答案、单位、验证结果和适用边界。**行文遵循 [行文指引](writing.md)：像向评委讲解一样把想法讲清楚，不堆套话、不刻意降 AI 率。** 摘要核心数字与正文使用同一绑定 ID；缺件或尚未验证的部分在摘要和正文都说明，保留能用证据支撑的结论。写作时随用随标出处，核对引用真实性、图表的来源和单位，保留实际的 AI 辅助记录。

## 环境自检（启动项目前先做）

在写第一行代码或第一段论文之前，先运行环境自检，让 Agent 提前把依赖问题解决好，避免中途卡住：

```text
python scripts/env_check.py          # 列出每项依赖状态及修复方法
python scripts/env_check.py --json   # 供 Agent 读取的结构化结果
```

需要 Python 3.10+、`PyMuPDF`、Pandoc 与一个 LaTeX 引擎（XeLaTeX 首选，LuaLaTeX 可替代；中文正文字体优先用系统宋体/黑体，Linux 上优先思源 Noto Serif/Sans CJK SC 并以 `fontset=none` 显式配置，都没有才退回 Fandol，见 writing.md 排版细则）。**Pandoc 2.x 与更老版本的高亮开关不同**（`--syntax-highlighting=none` / `--no-highlight`），`paper.py` 会先探测 `pandoc --help` 再择一，云端容器里的老版 Pandoc 也不会因未知参数中断。脚本会实际试编译一份中文文档来确认中文可用，而不只是检查命令存在。求解代码的额外依赖（如 numpy/scipy/matplotlib）按项目需要单独安装。

**工具链是一串回退，不是一道门。** 任何一环缺了都先走下一条，只有全部不可用才退回"只交付 Markdown 源稿并记录限制"：

| 环节 | 首选 | 回退 | 再回退 |
|---|---|---|---|
| Markdown → LaTeX | `pandoc` | **`.tex` 直通**：直接写带 `{{claim:id}}` 的 `paper.tex`，跑 `paper.py paper.tex claims.json --input-format tex`（跳过 pandoc，绑定与校验照旧） | — |
| LaTeX → PDF | `xelatex` + `ctexart` | `lualatex` + `ctexart` | `lualatex`/`xelatex` + `article` + `assets/layout_lualatex.tex`（无 ctex） |
| PDF 校验 | `PyMuPDF`（fitz） | `pdfinfo` + `pdftotext`（poppler） | —（无校验就不算交付） |

`paper.py` 自动探测并选择，`--engine xelatex|lualatex` 可在真机上强制指定；审计 JSON 里的 `engine`、`pdf_backend` 记录本次实际用了哪条链路，交付说明里照抄这两个值即可说明复现条件。

## 编译与核对

Windows 无 Python 命令时可用 `uv run --python 3.12 python`。从 Skill 根目录运行：

```text
python scripts/paper.py 项目/paper.md 项目/claims.json --out 项目/build
python scripts/paper.py 项目/paper.tex 项目/claims.json --out 项目/build --input-format tex
python scripts/paper.py 项目/paper.md 项目/claims.json --out 项目/build --engine lualatex
```

`--input-format auto`（默认）按扩展名判断；`.tex` 直通模式下同样要求正文与附录标记各一处，且文件本身是完整 LaTeX 文档（含 `\begin{document}`）。

图表路径相对源稿目录。正文和附录位置必须分别预留独立行 `<!-- cumcm:body -->` 与 `<!-- cumcm:appendix -->`，脚本自动分页。`claims.json` 将每个 `{{claim:编号}}` 绑定到相对路径下的 JSON 结果、JSON Pointer、数值精度及证据。数值主张可复用，单纯推导稿可提供空对象。

编号附录区块的用法见 [论文模板](../assets/paper-template.md)。使用 `cumcmAppendixBox` 时自动加载附录样式，运行所需 TeX 包为 `tcolorbox`、`fvextra` 及其依赖。回到最终成品，逐页检查附录框底边是否接上侧边，清单路径是否能对应包内文件。

同目录可提供 `claims.json` 和结果文件给审稿。`paper.py --check` 仅核对已生成且保留原绑定记录的论文，发现绑定数字、源稿或排版文件变化即要求复查。**手写数字、文献、公式和结论的实质正确性不由绑定保证，需要独立审稿复核**（见 [审稿](review.md)）；审计报告里的 `warnings` 会列出图表缺单位/来源、摘要手写数字、宽表多 `c` 列、符号表一行多符号、`\noindent` 误用、模型评价写成散文（`evaluation_not_itemized`）等待核对线索。

源稿同目录的 `glossary.json`、`symbols.md`、`assumptions.md` 会进入版本指纹。`scripts/consistency_check.py` 自动执行：术语禁用别名定位行号（`term_alias`，error，令 `consistency_ok=false`）、文末孤立文献与正文越界/断号（warning）、高频符号未登记（warning）、关键假设未在评价/局限性中复核（warning）。文献真实性及“引用句到底借鉴了什么”仍需人工/独立审稿核实，静态编号匹配不能替代文献对话。

结构报告记录 PDF 页数、A4、文件体积、摘要与正文位置、已绑定数字，以及版式硬检查：首页无页码且正文从 1 起连号、关键词留在第 1 页、**第 2 页必须从“一、问题重述”开始**、标题三段间距（题目→摘要 14pt、摘要→正文 10pt）、摘要填充率。编译时还会跑一次正文内容门禁（`scripts/quality_gate.py`），**共 9 条，全部只提示、不判失败，但必须逐条回修或写清不改的理由**：

| # | 门禁类型 | 抓什么 |
|---|---|---|
| 1 | `empty_claim_words` | 空话结论：“效果显著”“性能良好”而无数值、无对照 |
| 2 | `analysis_has_formula` | 问题分析章出现编号公式（该章只许文字与转化思路） |
| 3 | `figure_no_discussion` | 引用图/表后的解读不足 100 字（缺锚点/归因/启示） |
| 4 | `abstract_contamination` | 摘要混入赛事名、年份、源码文件名 |
| 5 | `bib_inline_comment` | 参考文献条目末尾挂括号自述（“本文引用自此”） |
| 6 | `analysis_generic_citation` | 问题分析用“文献[x]的假设—建模—检验思路”凑数 |
| 7 | `formula_wall` | 连续堆 3 个以上公式、公式间无文字过渡（`check_subject_to_wall`） |
| 8 | `thousand_separator_mixed` | **千分位混用**：同篇里 `1,234` 与 `1234`、`12,345` 与 `1.2345 万` 并存，读者无法判断量级 |
| 9 | `table_missing_unit` | **表格缺单位**：表头/表注未交代量的单位，或单位藏在正文而表内裸数 |

第 8、9 条是最容易被忽略的两条：千分位混用多数来自“摘要用万、正文用千分位、表格又用原值”，统一到一种写法即可；表格缺单位则要补在表头（`能耗（kWh）`）或表注（`注：除特别说明外，能量单位为 kWh`）。另目检字形、公式、图表、页脚、可读性和正文/附录匿名。排版时逐问回答赛题，保证数字口径和单位明确；**图表按 [图表指引](figures.md) 制作用 matplotlib/Graphviz 出矢量图、带单位与来源、真实数据驱动**；参考文献遵守 [行文指引](writing.md) 的中文占比与真实性要求。说明基线、检验和适用边界。最后根据验证结果写摘要。

`assets/layout.tex` 已统一处理：全篇首行缩进两字符（含标题后首段）、标题层级字号、图表题居中加粗且表题在上、`longtable` 表格小一号、参考文献正文小一号。**逐页目检的实用做法**：用 pymupdf 把每页按 100 dpi 渲染成 PNG 再逐张看，重点查第 1 页摘要版式、每章首页首段缩进、表格页是否被拆断、图是否被挤到下一页、参考文献是否只剩两三行的孤儿页。只在阅读器里翻页很容易漏掉这些。

完整工作流的定稿检查用 `workflow.py audit` 和 `paper.py --check`。在正式交付前让团队确认审稿后的结果与结论，对同一版 `build/paper.md` 或 PDF 做 [无意重复检查与行文核对](originality.md) 并保存 `originality.json`。交付说明列已验证小问、剩余限制、复跑入口和实际检查覆盖；本地检测报告保留在内部资料中。

**提交打包（最后一步）**：按 [提交规范](submission.md) 执行——运行 `python scripts/package.py 项目目录 --desktop 桌面路径`，在桌面生成"参赛作品"（论文 PDF + 支撑材料 zip）与"建模过程存档"（全部产出）两个文件夹；支撑材料按严格白名单打包、一级大文件夹纯中文（源程序/计算结果/论文图表/自查数据），输出清单摘要供逐项确认，并做提交前自检（文件大小、匿名关键词、AI 工具名与非专业命名残留、代码调试残留与本机绝对路径、PDF 元数据、官方 AI 声明是否在位）。清除 AI 腔与工具名残留，但**保留官方强制的 AI 使用声明与详情**；定稿后先生成 MD5 再上传一致文件。

最后用 `verify_submission.py` 核验准备交付的实际目录或外层 ZIP。论文有多种已约定的交付格式时，逐份核对标题、图表顺序、摘要数值和附录路径。用于比赛的文件名与上传方式按 [提交规范](submission.md) 和当届要求执行。
