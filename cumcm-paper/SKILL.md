---
name: cumcm-paper
description: 专用于全国大学生数学建模竞赛（CUMCM、数模国赛）本科组。根据本科组历年真题和模拟题及附件完成审题、建模、求解、复现与中文参考论文，辅助本科组正式参赛队核验自主成果，或审稿、检查本地无意重复与行文质量。以多路线比较和严谨的审题/路线审核点保证解题正确，以可复现流程和隔离审稿保证成果可信。
---

# 国赛本科组数学建模论文

把一道本科组赛题做成一篇**正确、可复现、规范、可交付**的中文论文。

**核心原则**
- **正确优先**：能正确、完整、可验证地解题是底线；创新是加分项，绝不为创新牺牲正确性。
- **别装**：能用简单模型就不上复杂模型，能拆成子问题精确求解就不硬上高端方法，跑不动的方法等于没有方法。
- **审题和路线不能选偏**：这两步选偏，后面再工整也是错的，各设审核点逐条把关。
- **诚实交付**：缺件、不可行、证据不足的小问如实标注，不伪造结果。

## 不可绕过铁律（换任何模型、任何 Agent 都必须执行）

1. **严禁自写导言区**：不得绕过 `scripts/paper.py` + `assets/layout.tex`（无 ctex 时 `assets/layout_lualatex.tex`）自己手搓 LaTeX 导言区、直接调 `xelatex`/`pdflatex` 交付。手搓必然丢掉：首页无页码、中文一级标题居中、图表题五号加粗、三线表留白、参考文献悬挂缩进、AI 声明位置。**版式只能由脚本产出**。
2. **交付必须附校验回执**：无论 `strict` 还是 `express`，最终答复里必须贴 `build/paper-audit.json` 的核心字段——`engine`、`pages`、`claims` 绑定数、`checks` 中全部为 `true` 的项、`warnings` 条数。**缺这份回执 = 未通过 Skill 交付**，不要声称"已完成"。

回执模板（照抄数字，不要编）：

```
校验回执：engine=xelatex, pages=26, claims=17
checks=true：abstract_one_page, body_starts_with_section, no_generated_toc,
             no_page_number_on_cover, has_ai_declaration, bibliography_cited_in_body,
             no_colon_in_captions, no_float_before_appendix, float_placement_H, …
warnings=3
```

3. **warning 不是通过**：`paper.py` 退出码 0 只说明没有硬阻断项，`warnings` 必须逐条回修或明确记录"为什么不改"。凡是 `figure_table_ref_range`、`term_alias` 这类 error 级提示（`consistency_ok=false`），一律当作失败处理。

## 10 条红线速查卡（弱模型没读 references/ 时，至少守住这 10 条）

1. 首页**无页码、无目录页、无默认页眉、不写赛题名副标题**（"2026 年高教社杯……"）；题目三号 16pt，下方直接"**摘　要**"（三号 16pt 加粗、字间空一格、段前段后各 1 行，摘要正文单倍行距）。
2. 摘要每问开头**必须中文数字**："**针对问题一，**""**针对问题二，**"（连"针对"一起加粗、中文逗号），**严禁"针对问题 1，"**。
3. 一级标题"一、 问题重述"：中文数字、四号黑体 14pt、居中、纯黑、无缩进、无冒号，段前段后各 6pt。
4. 二三级标题：小四黑体 12pt 加粗、**顶格左对齐**、无缩进，段前段后各 6pt；不用彩色、不缩进成段。
5. `三、 模型假设`：章首先一句缩进 2 字符的引导语，条目**不用 `1. 2. 3.` / `（1）（2）` 列表**；每条**两段式**——第一段 `**假设一：核心假设一句话概括。**`（中文数字 + 中文冒号、整句加粗、句末句号、独占一行），第二段换行另起，写题面依据与作用范围（常规宋体小四、不加粗）。
6. 符号表固定 **3 列（符号 / 符号意义 / 备注·单位）**、顶满版心、符号列 Times New Roman 斜体、**一行一个符号**；对齐行写 `|:---:|:---|:---:|`（符号居中、意义左对齐、备注居中），无量纲填 `—`。
7. 必配图 1（背景/场景图）与图 2（三栏技术路线图），和数据图一样必须目检。
8. 图题表题"五号、**宋体+Times New Roman 加粗**、居中、无冒号"；表题在上、图题在下。
9. 参考文献**正上方**必须有 2 行标准 AI 声明；文末每条文献**正文必须有引用**；正文（不含摘要附录）**≤ 20 页**、单倍行距。
10. 所有图表（数据图、示意图、流程图）**交付前逐张视觉目检零重叠**：X 轴日期密集时用 `plot_style.set_date_axis(ax)`，柱状图统一五色板、不许单柱彩虹。

## 小问列举格式（`一、问题重述` / `1.2 问题提出` 硬规则）

在“问题重述 / 问题提出”里分条列出各小问时，只认这一种写法：

- **段首用加粗中文数字**：**问题一**、**问题二**、**问题三**、**问题四**；**严禁** `（1）（2）（3）（4）`、`1. 2. 3.`、`① ② ③`（`1. 2. 3.` 全篇不用，假设条目也改走“假设一：”两段式）。
- **引导词后不加任何标点**：不写冒号、顿号、逗号、句点，**只空 1 个全角空格（U+3000）**再接正文。
- **每问独立成段**：正文首行缩进 2 字符、宋体小四 12pt、单倍行距，段间不空行。

```
**问题一**　在电价固定、负载和光伏发电功率均已知的条件下，建立……
**问题二**　考虑负载和光伏发电功率的逐日随机变化，建立……
**问题三**　在问题二的基础上，引入……
```

细则与完整示例见 `references/writing.md` 第三章“问题重述 → 小问列举格式”，模板见 `assets/paper-template.md`。

## 小问段首引导格式（三处对照，防混用）

摘要、问题重述、问题分析都用中文数字起头，但**标点、加粗范围、字族各不相同**，照下表逐字对齐，不许互相串：

| 位置 | 段首写法 | 标点 / 空格 | 字体 |
|---|---|---|---|
| 摘　要 | `**针对问题一，**正文内容` | 连“针对”一起加粗，中文逗号衔接 | 宋体加粗 |
| 一、问题重述（1.2 问题提出） | `**问题一**　正文内容` | **引导词后无任何标点**，空 1 个全角空格（U+3000）接正文 | 宋体加粗 |
| 二、问题分析 | `**问题一：核心主题短语**　分析正文` | 中文冒号连接 8–14 字主题短语，**短语末尾不再加标点**，空 1 个全角空格接正文 | 引导词整段**黑体加粗**，正文宋体 |

另有一处常被写串：`三、 模型假设` 的条目主句写 **`假设一：核心假设一句话概括。`**（中文数字 + 中文冒号 + 句末中文句号，**整句加粗、独占一行**），依据说明**换行另起一段**（宋体常规、不加粗），**不用 `1. 2. 3.` 或 `（1）（2）` 列表**。

**二、问题分析逐问段落（硬规则）**：

- 每问独立成段、首行缩进 2 字符；段首统一 `问题一：本问核心主题短语`（中文数字 + 中文冒号 `：` + 8–14 字核心主题短语），**整段引导词黑体加粗、小四 12pt**，末尾不加标点，空 1 个全角空格后直接接分析正文。
- 分析正文常规宋体小四，**只对最关键的核心概念、核心矛盾或关键结论短语适度加粗**，不许整段乱加粗。
- **严禁**写成“对于问题 1，”“（1）”“问题 1：”，也**不许把小问做成二级标题** `2.1 / 2.2`——问题分析要压在一页以内。

```
**问题一：确定性条件下的最优购电策略**　负载、光伏和电价均已知，没有预测误差，不需要设置购电裕度。购电量由净负载与储能充放电共同决定，可通过线性规划优化储能的充放电时机。

**问题二：不确定条件下的计划购电策略**　负载和光伏逐日随机变化，在每天 0:00 确定全天购电计划……

**问题三：引入日内预报的多阶段购电策略**　在问题二的基础上，管理者可在……
```

## 文档导航地图（先读这里，知道每步去哪查规则）

整套 skill 的规则分散在 `references/` 下，**按建模的实际顺序读**，不要一次全读。每个阶段只读对应的那份：

| 时机 / 阶段 | 读这份文档 | 它管什么 |
|---|---|---|
| **全程**（规则红线） | `references/contest-rules.md` | 官方规则链接、提交与匿名红线、AI 使用披露 |
| **启动前** | `references/delivery.md` 的"环境自检"节 | 跑 `env_check.py`，提前解决依赖 |
| **流程骨架**（9 阶段怎么流转） | `references/workflow.md` | 每阶段输入/产物/验收、命令、回退 |
| **阶段 1–3 审题·数据·建模** | `references/modeling.md` | 审题审核点、数据体检、路线阶梯、路线审核点、小规模试算、模型定型、按题型验证 |
| **阶段 6→7 论证蓝图** | `references/workflow.md` + `assets/claim-evidence.example.md` | 正文前锁死 3–4 条核心主张，逐条填证据、基线、潜在质疑与回应边界 |
| **阶段 7 写作** | `references/writing.md` | **以 claim-evidence 为叙事脊柱**、摘要、**问题分析硬性契约**、**小问六节骨架（唯一口径）**、三维验证写作、文献真实检索与实质对话、版式、**句式结构反 AI 化**、三组正反例锚点 |
| **阶段 7 对标**（可选，想冲高分时） | `references/benchmark.md` | 逐节拆解公开优秀论文、章内六节骨架（与 writing.md 同口径）、八个深度动作、差异清单模板、对标红线 |
| **阶段 7 图表** | `references/figures.md` | **非数据亮点图能力分级路由（生图优先→搜图/HTML 模板/TikZ 兜底，强制目检）**、三类视觉标准 A/B/C（背景双子图、莫兰迪三栏路线图、工程双分支流程图）、**任务→组合图型映射表**、**三层信息密度**、数据图零重叠五底线（plot_style）、图 1/图 2 必备图、图例防压线与表格防挤压、自查清单 |
| **阶段 8 审稿** | `references/review.md` + `assets/rebuttal.example.md` | 隔离子 Agent、CRITICAL/MAJOR/MINOR 分级、Rebuttal 逐条关闭、CRITICAL 二次复核门禁 |
| **阶段 9 交付** | `references/delivery.md`、`references/originality.md` | 编译 PDF、数值绑定、无意重复检查 |
| **最后 提交打包** | `references/submission.md` | 提交内容、命名规则、MD5 流程、匿名与 AI 痕迹清查、桌面两个文件夹 |
| **按需**（特定方法/工具选型） | `references/upstream.md` | GitHub 单项模块参考 |

脚本：`scripts/env_check.py`（环境自检，含工具链回退与浏览器探测）、`workflow.py`（流程状态机+审计+论证蓝图/Rebuttal 门禁）、`paper.py`（编译+数值绑定+版式校验+内容门禁+静态一致性）、`quality_gate.py`（正文内容门禁）、`consistency_check.py`（术语禁用别名、文献双向引用、符号登记、假设边界复核）、`originality.py`（本地检查）、`package.py`（桌面打包+提交自检）。绘图样式：`assets/plot_style.py`；论证与审稿模板：`assets/claim-evidence.example.md`、`assets/rebuttal.example.md`、`assets/glossary.example.json`；流程图模板：`assets/flowchart_templates/`（莫兰迪三栏路线图 + 标准工程双分支算法流程图 + TikZ 兜底）；无 ctex 环境的兜底排版头：`assets/layout_lualatex.tex`。

## 适用赛题

仅处理全国大学生数学建模竞赛本科组题目及面向本科组的模拟训练题。遇到国赛真题，结合题面、年份和[当届规则](references/contest-rules.md)确认本科组适用性。已确认归属其他组别的题目，说明其组别并结束本 Skill 的处理。用户明确用于本科组的自编或模拟题可直接训练；没有题号的本科组论文也可审稿。

## 选择工作方式

- **训练或赛后复盘**：从已公开的本科组真题或模拟题和附件开始，完成建模、实际求解、验证和成稿。只要单一环节时直接执行该环节。
- **正式赛期**：读 [当届规则](references/contest-rules.md)。由参赛队主导核心假设、建模、分析及结论，协助实验、复核、调试、排版和写作，留存实际使用和人工核验记录。核心建模决策缺失时继续做能做的辅助工作，列出待队伍决定的事项。
- **审稿**：按严重度和小问、页码或证据编号定位问题。材料齐备时复跑首要结论。仅收到论文时照常审阅，计算结果注明待复现。

明确为往题或模拟题时直接按训练处理。疑似正在比赛且用途不明时先清点材料并核实比赛状态。正式参赛材料在本地处理，使用当届规则允许的资料。

### 两种节奏：严格模式 / 快跑模式

九阶段是骨架，不是仪式。先选节奏，再决定要写多少过程文档：

| 维度 | `strict`（正式赛期、深度打磨） | `express`（赛后复盘、快速端到端） |
|---|---|---|
| 启动命令 | `workflow.py init --mode contest --pace strict` | `workflow.py init --mode training --pace express` |
| 过程文档 | 九阶段各自成文（problem/data/routes/assumptions/symbols/model/execution/validation…） | **只写 4 组核心产物**：`model_plan.md`（审题+体检+路线+假设符号+求解记录+三维验证）、`claim-evidence.md`、`claims.json`、`paper.md`+审稿与交付记录（review/rebuttal/delivery） |
| 人工确认 | 保留三处停顿：路线、假设与模型、最终结果 | 后置到成稿后统一复核，中途只在缺件或冲突时提问 |
| 可信底线 | 数值绑定、基线对比、版式硬校验、匿名审计、独立审稿 | **完全一致，一项不放松** |

快跑不是"降标准"，只是"少写中间文档"：`coverage.json`、`audit.json`、`logs/`、`build/` 是机器生成或校验的结构化证据，不算写作负担。**数值绑定、消融验证、独立审稿、版式门禁四条底线一项不放松**——缺 `model_plan.md` 里的小问清单、缺基线/消融/失效记录、缺 `claims.json` 绑定、缺论证蓝图、缺分级审稿与 Rebuttal 闭环，照样卡住。

**express 端到端最短命令链（照抄即可）：**

```text
python scripts/workflow.py --root 项目 init --mode training --pace express
# 写 model_plan.md：## Q1…小问清单 + 数据体检 + 路线 + 假设符号 + 求解记录 + 三维验证
python scripts/workflow.py --root 项目 complete 1
python scripts/workflow.py --root 项目 complete 2
python scripts/workflow.py --root 项目 complete 3
python scripts/workflow.py --root 项目 run --id solve-01 --input solve.py --input 附件.json --output results.json -- python solve.py
python scripts/workflow.py --root 项目 complete 4 --run solve-01
python scripts/workflow.py --root 项目 complete 5
# 写 coverage.json（逐问→证据/绑定）
python scripts/workflow.py --root 项目 complete 6
# 写 claim-evidence.md + paper.md + claims.json
python scripts/workflow.py --root 项目 complete 7
python scripts/workflow.py --root 项目 audit
# 隔离子 Agent 审稿 → review.md；逐条回应 → rebuttal.md
python scripts/workflow.py --root 项目 complete 8
python scripts/paper.py 项目/paper.md 项目/claims.json --out 项目/build
python scripts/originality.py 项目/build/paper.md --out 项目/originality.json
# 写 delivery.md（交付说明：复跑入口、验证范围、保留限制）
python scripts/workflow.py --root 项目 complete 9
```


## 从赛题到论文（九阶段 + 提交打包）

完整项目按 [workflow.md](references/workflow.md) 启动和续跑，`scripts/workflow.py` 记录状态、运行和变更。三处人工确认是赛题或路线、关键假设与模型、最终结果与结论，只记录真实确认。每阶段标注了该读的文档。

1. **审题**：整理 `problem.md`，列逐问输入/输出/约束/依赖，找题眼，**过审题审核点**。→ 读 `modeling.md`
2. **数据**：`data.md` 记录附件、单位、清洗、来源；**做数据体检（量纲/合理性/不盲信官方数据）**。→ 读 `modeling.md`
3. **定路线与模型**：多路线比较，**过路线审核点 + 小规模试算**，再写假设/符号/模型稿并人工确认。→ 读 `modeling.md`
4. **求解**：实际编程运行，登记运行与产物；智能算法多次运行取平均。→ 读 `modeling.md`
5. **验证**：完成主模型 vs 基线、1–2 项消融、失效边界/反例三维验证，另做题型所需的边界、扰动与敏感性。→ 读 `modeling.md`
6. **逐问闭环**：`coverage.json` 逐问对应回答、模型、证据；不足的标受限/未答。**随后先生成 `claim-evidence.md`，再进入正文。**→ 读 `workflow.md`
7. **成稿**：以论证蓝图为叙事脊柱写正文与摘要、绑数字、做图表、真实文献实质引用、遵守排版规范；想冲高分时按 `benchmark.md` 做一次逐节对标并写差异清单。→ 读 `writing.md` + `benchmark.md` + `figures.md`
8. **审稿**：自动审计 + 隔离子 Agent 独立复核，意见分级编号；`rebuttal.md` 逐条关闭，CRITICAL 强制隔离二次复核。→ 读 `review.md`
9. **交付**：编译 PDF、无意重复检查、合规核对。→ 读 `delivery.md` + `originality.md` + `contest-rules.md`
10. **提交打包**：在桌面生成"参赛作品"（论文 PDF + 支撑材料 zip）和"建模过程存档"（全部产出）两个文件夹；支撑材料按严格白名单打包、一级大文件夹纯中文（源程序/计算结果/论文图表/自查数据），`figures/` 只交 PNG/PDF 成图（`.html` 制图源文件与赛题原始附件——含英文名 `Data01_*.csv`——都不进包），输出带体积的清单摘要+"未进包及原因"，做提交前自检（大小/匿名/AI 痕迹/调试残留/PDF 元数据/官方 AI 声明），再按 MD5 流程上传。→ 读 `submission.md`，跑 `scripts/package.py`

## 真题实战：端到端跑一道题

拿到真题后按此推进。前四步决定成败，后面把正确的过程变成可信、可交付的论文。

| 步骤 | 做什么 | 关键产物 / 卡点 |
|---|---|---|
| 0 准备 | 提供题面 PDF 与全部附件；跑 `env_check.py` | 依赖就绪 |
| 1 审题 | 读题、拆小问、找题眼，**过审题审核点** | `problem.md`；`complete 1` |
| 2 数据 | 数据体检、清洗、查来源 | `data.md`；`complete 2` |
| 3 定路线 | 多路线比较，**过路线审核点 + 小规模试算** | `routes/assumptions/symbols/model.md`；`confirm route`、`confirm assumptions`、`complete 3` |
| 4 求解 | 实际编程运行，登记运行与产物 | `run --id ...`、`complete 4` |
| 5 验证 | 基线 / 消融 / 失效边界，另加边界、扰动、敏感性 | `validation.md`；`complete 5` |
| 6 闭环 | 逐问对应回答、模型、证据；**先生成论证蓝图再写正文** | `coverage.json`、`claim-evidence.md`；`complete 6` |
| 7 成稿 | 按主张组织正文与图表、绑数字、真实文献实质引用、规范排版 | `paper.md`、`claims.json`、`figures/`；`complete 7` |
| 8 审稿 | 自动审计 + 隔离独立复核 + 分级 Rebuttal 闭环 | `audit.json`、`review.md`、`rebuttal.md`；`complete 8` |
| 9 交付 | 编译 PDF、无意重复检查、合规核对 | `confirm results`、`complete 9` |
| 10 提交打包 | 桌面生成提交版+过程存档，自检后按 MD5 上传 | `python scripts/package.py 项目 --desktop 桌面`；读 `submission.md` |

## 关于自带样例

`examples/` 下的 forecasting、optimization 是**流程自测夹具**，仅用于验证九阶段机制、数值绑定和回退能跑通（`verify.py`、`verify_workflow.py`），不代表本 Skill 的建模难度上限，也不作为写作或解法范本。真题实战直接用上面的步骤完整跑一篇论文。
