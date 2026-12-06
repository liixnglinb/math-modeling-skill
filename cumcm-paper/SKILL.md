---
name: cumcm-paper
description: 专用于全国大学生数学建模竞赛（CUMCM、数模国赛）本科组。根据本科组历年真题和模拟题及附件完成审题、建模、求解、复现与中文参考论文，辅助本科组正式参赛队核验自主成果，或审稿、检查本地无意重复与行文质量。以多路线比较和严谨的审题/路线审核点保证解题正确，以可复现流程和隔离审稿保证成果可信。
---

# 国赛本科组数学建模论文

把一道本科组赛题做成一篇**正确、可复现、规范、可交付**的中文论文。

正式提交执行当届赛事的明确要求。赛事留给参赛队决定的版式，优先采用用户明确指定的 skill、参考图和修改意见。截图只用来确定本次要求的版面、图形或表格，示例论文的文字、数值、编号和水印均不进入交付物。

**核心原则**
- **正确优先**：能正确、完整、可验证地解题是底线；创新是加分项，绝不为创新牺牲正确性。
- **别装**：能用简单模型就不上复杂模型，能拆成子问题精确求解就不硬上高端方法，跑不动的方法等于没有方法。
- **审题和路线不能选偏**：这两步选偏，后面再工整也是错的，各设审核点逐条把关；**诚实交付**，缺件、不可行、证据不足的小问如实标注，不伪造结果。

## 不可绕过铁律

1. **严禁自写导言区**：不得绕过 `scripts/paper.py` + `assets/layout.tex`（无 ctex 时 `assets/layout_lualatex.tex`）手搓导言区或直接调 `xelatex` 交付——手搓必然丢掉首页无页码、一级标题居中、图表题五号加粗、三线表留白、参考文献悬挂缩进、AI 声明位置。**版式只能由脚本产出**。
2. **交付必须附校验回执**：无论 `strict` 还是 `express`，最终答复里贴 `build/paper-audit.json` 的核心字段（照抄数字，不要编）：`engine`、`pages`、`claims` 绑定数、`checks` 全为 `true` 的项、`warnings` 条数。**缺回执 = 未通过交付**。
3. **warning 不是通过**：退出码 0 只说明没有硬阻断项，`warnings` 必须逐条回修或明确记录"为什么不改"；`figure_table_ref_range`、`term_alias` 这类 error 级提示（`consistency_ok=false`）一律按失败处理。

## 10 条红线速查卡（弱模型没读 references/ 时，至少守住这 10 条）

1. 首页**无页码、无目录、无默认页眉、不写赛题名副标题**；题目三号 16pt，下方直接"**摘　要**"（三号 16pt 加粗、字间空一格、段前后各 1 行、摘要单倍行距）。
2. 摘要每问一个自然段，开头用加粗的“针对问题一，”。问题重述及问题分析也各按一问一段组织。
3. 一级标题默认黑体 15pt 居中，使用中文编号，顿号后留 0.25em，段前后各 9pt。按用户参考图调整时整篇保持同层一致。二三级小四黑体 12pt 加粗、**顶格左对齐**。
4. `模型假设` 条目**不用列表**，走两段式（见下表）；符号表固定 **3 列（符号 / 意义 / 备注·单位）**、符号列 TNR 斜体、一行一个符号，对齐行 `|:---:|:---|:---:|`，无量纲填 `—`。
5. 必配图 1（背景/场景）与图 2（三栏技术路线）。图题在下，表题在上，均用五号宋体与 Times New Roman 加粗居中。默认只写编号与名称，来源、单位和口径写在相邻正文、注释或数据标签中。
6. 参考文献正上方按标准句填写 AI 使用声明。采用本 skill 默认附录版式时，附录 1 直接用“文件名／功能描述”两列无内线清单核对支撑包。后续附录按程序模块编号，跨页框每页都有底边。版式与 AI 详情见 [提交规范](references/submission.md)。国赛模板正文默认上限为 20 页，其他赛事按实际要求执行。文献均在正文引用。
7. 按读者的查阅任务选择图或表。保留的数值三线表逐列对齐，替代表格的图保留关键精确数字。用最终 PDF 的字号和尺寸逐张检查图例、注释框、数据线及页边距。
8. 结果数字走 `{{claim:id}}` 绑定，图、表、正文的指标定义、名称、单位和显示精度一致。正文交代复现实验所需的样本口径、对照方法、适用的候选参数与选择规则。
9. 小问不得漏答：每个小问在 `coverage.json` 有回答、模型、证据，答不了的标"受限/未答"并写清限制。
10. 不许出现"显著提升""效果良好"这类**无对照、无数值**的评价词；每个改进都要有基线对照与消融数字。

## 微排版速查表（完整示例只在 `references/writing.md`）

| 位置 | 段首写法 | 标点 / 空格 | 字族 |
|---|---|---|---|
| 摘　要 | `**针对问题一，**正文` | 连"针对"一起加粗，中文逗号 | 宋体加粗 |
| 问题重述 / 问题提出 | `**问题一**　正文` | 引导词后**无任何标点**，1 个全角空格 | 宋体加粗 |
| 问题分析 | `**问题一：核心主题短语**　正文` | 中文冒号 + 8–14 字短语，短语末不加标点，再 1 个全角空格 | 引导词**黑体加粗** |
| 模型假设 | 第 1 段 `**假设一：一句话概括。**` 独占一行；第 2 段另起写依据 | 中文数字 + 中文冒号 + 句末句号 | 主句加粗，依据宋体常规 |

**关键词**行写 `**关键词**　应急配送；设施规划`（标签后 1 个全角空格、词间分号、行前 12pt）。**小问列举禁令**：`（1）`、`1.`、`①` 一律不用，每问独立成段、首行缩进 2 字符。`paper.py` 只在**摘要 / 问题重述 / 问题分析三节内**自动规整段首与关键词空格并给出行号；这三节之外不做全局替换（正文里的"问题一"不会被误改），但写错也没人救，仍要自己盯。

## 每问骨架：双赛道弹性选择（先判赛道，再定节数）

| 轨道 | 适用题型 | 章内节次 |
|---|---|---|
| **A 轨道**（优化、预测、评价、统计，常见 B/C 题） | 有数据、有基线、有求解器 | `X.1 问题分析` → `X.2 数据预处理与基线分析` → `X.3 模型建立` → `X.4 模型求解与结果解读` → `X.5 敏感性分析` → `X.6 本章小结`（六节，顺序不换） |
| **B 轨道**（物理机理、几何建模、连续推导，常见 A 题） | 无表格数据、以方程与几何为主 | `X.2` 改为 `X.2 物理机理与无量纲简化`，或与 `X.3` 合并；连续推导类走**四节闭环**：`X.1 问题分析` → `X.2 机理建模与求解` → `X.3 数值验证与敏感性` → `X.4 本章小结` |

**判赛道只问一句**：这一问的核心交付物靠"数据→模型→求解"得来是 A，靠"假设→方程→解析/数值解"得来是 B。不许给机理题凑六节注水，也不许拿四节当借口省掉敏感性与小结；节名在 `writing.md` 第四章、`benchmark.md` 第二章、`assets/paper-template.md` 三处必须逐字一致。

## 文档导航地图（按建模顺序读，不要一次全读）

| 时机 / 阶段 | 读这份文档 | 它管什么 |
|---|---|---|
| **全程**（红线） | `references/contest-rules.md` | 官方规则链接、提交与匿名红线、AI 披露 |
| **启动前** | `references/delivery.md` 的"环境自检"节 | 跑 `env_check.py`，提前解决依赖 |
| **流程骨架** | `references/workflow.md` | 九阶段输入/产物/验收、命令、回退、两段式审稿时机 |
| **阶段 1–3 审题·数据·建模** | `references/modeling.md` + `references/problem-framing.md` | 前者管宏观题型阶梯与审核点；后者管**微观破题招式**（坐标系降维、无量纲化、Big-M 紧化、对偶影子价格、场景树递进、防泄漏回测等四类对照表） |
| **阶段 6→7 论证蓝图** | `references/workflow.md` + `assets/claim-evidence.example.md` | 正文前锁死 3–4 条核心主张并填证据、基线、质疑、回应 |
| **阶段 7 写作与对标** | `references/writing.md` + `references/benchmark.md` | 以论证蓝图为脊柱、摘要、问题分析契约、**双赛道章内骨架（唯一口径）**、三维验证写作、文献实质引用、反 AI 化句式；想冲高分再做逐节对标与差异清单 |
| **阶段 7 图表** | `references/figures.md` | **非数据亮点图路由：HTML/CSS 模板+无头浏览器第一、TikZ 第二，生图只画无字背景图**、三类视觉标准 A/B/C、图型映射表、数据图零重叠五底线、自查清单 |
| **阶段 8 审稿** | `references/review.md` + `assets/rebuttal.example.md` | 前置路线快审 + 终稿交付审稿两段式、CRITICAL/MAJOR/MINOR 分级、Rebuttal 闭环 |
| **阶段 9 交付与打包** | `references/delivery.md`、`references/originality.md`、`references/submission.md` | 编译 PDF、9 条内容门禁、无意重复检查、匿名清查、核验实际交付包与 MD5 |
| **按需** | `references/upstream.md` | GitHub 单项模块参考 |

脚本：`env_check.py`（环境自检）、`workflow.py`（状态机+审计+论证蓝图/Rebuttal 门禁）、`paper.py`（编译+数值绑定+版式校验+静态一致性+小问段首规整）、`quality_gate.py`（9 条内容门禁）、`consistency_check.py`（术语/文献/符号/假设边界）、`originality.py`（本地无意重复扫描）、`package.py`（桌面打包+提交自检）、`verify_submission.py`（复核实际提交文件）、`verify_smoke.py`（一键冒烟）。绘图 `assets/plot_style.py`；流程图 `assets/flowchart_templates/`；无 ctex 兜底 `assets/layout_lualatex.tex`。

## 适用赛题与工作方式

主要面向国赛本科组题目与模拟训练。用户明确指定用本 skill 处理其他数学建模赛题时，沿用审题、建模、验证和写作工作流，先确认当届的提交、页数、匿名及 AI 披露要求。

训练/复盘：从真题或模拟题与附件开始完整走建模、求解、验证、成稿，只要单一环节就直接执行该环节。正式赛期：读当届规则，由参赛队主导核心假设、建模、分析及结论，本 Skill 协助实验、复核、调试、排版与写作并留痕，核心建模决策缺失时只做辅助并列出待定事项。审稿：按严重度与定位（小问/页码/证据编号）列问题，材料齐备时复跑首要结论，仅收到论文时注明待复现。

## 两种节奏

| 维度 | `strict`（正式赛期、深度打磨） | `express`（赛后复盘、快速端到端） |
|---|---|---|
| 启动与过程文档 | `init --mode contest --pace strict`，九阶段各自成文 | `init --mode training --pace express`，**只写 4 组**：`model_plan.md`、`claim-evidence.md`、`claims.json`、`paper.md` + 审稿交付记录 |
| 人工确认与审稿 | 三处停顿 + 阶段 8 终稿审稿 | 确认后置，改成**两段式**：阶段 3 后前置路线快审（推荐，可 `--skip-pre-review` 跳过）+ 阶段 8 终稿审稿 |

快跑不是降标准，只是少写中间文档：`coverage.json`、`audit.json`、`logs/`、`build/` 都是机器生成的结构化证据，不算写作负担；缺 `model_plan.md` 小问清单、缺基线/消融/失效记录、缺 `claims.json` 绑定、缺论证蓝图、缺分级审稿与 Rebuttal 闭环，照样卡住。**数值绑定、基线对比、版式硬校验、匿名审计、独立审稿五条底线两模式完全一致。**

**express 端到端最短命令链：**

```text
python scripts/workflow.py --root 项目 init --mode training --pace express
# 写 model_plan.md（## Q1…小问清单 + 数据体检 + 路线 + 假设符号 + 求解记录 + 三维验证）
python scripts/workflow.py --root 项目 complete 1
python scripts/workflow.py --root 项目 complete 2
python scripts/workflow.py --root 项目 complete 3    # 提示做前置路线快审；不具备子 Agent 时加 --skip-pre-review
python scripts/workflow.py --root 项目 run --id solve-01 --input solve.py --input 附件.json --output results.json -- python solve.py
python scripts/workflow.py --root 项目 complete 4 --run solve-01
python scripts/workflow.py --root 项目 complete 5
python scripts/workflow.py --root 项目 complete 6    # 先写 coverage.json
python scripts/workflow.py --root 项目 complete 7    # 先写 claim-evidence.md + paper.md + claims.json
python scripts/workflow.py --root 项目 audit
python scripts/workflow.py --root 项目 complete 8    # 隔离子 Agent 终稿审稿 → review.md、rebuttal.md
python scripts/paper.py 项目/paper.md 项目/claims.json --out 项目/build
python scripts/originality.py 项目/build/paper.md --out 项目/originality.json
python scripts/workflow.py --root 项目 complete 9    # 先写 delivery.md
```

## 九阶段一览

1. **审题**：`problem.md` 列逐问输入/输出/约束/依赖、找题眼，过审题审核点；按 `problem-framing.md` 圈出题面信号词与对应转化动作。→ `modeling.md`
2. **数据**：`data.md` 记附件、单位、清洗、来源，做数据体检（量纲/合理性/不盲信官方数据）。→ `modeling.md`
3. **定路线与模型**：多路线比较、过路线审核点 + 小规模试算，**从 `problem-framing.md` 落地至少 1 项深挖动作**，再写假设/符号/模型稿；express 后接前置路线快审。→ `modeling.md` + `problem-framing.md`
4. **求解**：实际运行并登记运行与产物；智能算法多次运行取平均。→ `modeling.md`
5. **验证**：主模型 vs 基线、1–2 项消融、失效边界三维验证，另做题型所需的边界与敏感性。→ `modeling.md`
6. **逐问闭环**：`coverage.json` 逐问对应回答/模型/证据，不足的标受限或未答；**先生成 `claim-evidence.md` 再进正文**。→ `workflow.md`
7. **成稿**：以论证蓝图为脊柱写正文与摘要、绑数字、做图表、真实文献实质引用、守版式；想冲高分按 `benchmark.md` 逐节对标并写差异清单。→ `writing.md` + `figures.md`
8. **审稿**：自动审计 + 隔离子 Agent 终稿审稿，意见分级编号；`rebuttal.md` 逐条关闭，CRITICAL 强制隔离二次复核。→ `review.md`
9. **交付与打包**。编译 PDF、逐页目检、桌面生成“参赛作品”和“建模过程存档”。更新已有交付时先在临时目录重建并验证，再替换用户指定的版本。最后用 `verify_submission.py` 读取实际准备提交的目录或外层 ZIP，核对内外层及最终文件的 MD5。→ `submission.md`

## 关于自带样例

仓库根 `examples/` 下有三套夹具：`mini-opt/`（**一键冒烟**，最小国赛风格优化算例，覆盖 express 全链）、`forecasting/`、`optimization/`（流程与数值绑定回归）。它们只验证九阶段机制、数值绑定、版式门禁与回退能跑通，**不代表建模难度上限，也不作为写作或解法范本**。冒烟命令（在仓库根执行）`python cumcm-paper/scripts/verify_smoke.py`：依次跑 `env_check.py` → `workflow.py` express 全流程 → `quality_gate.py` → `consistency_check.py` → `paper.py`（无 LaTeX 记 SKIP）→ `package.py`，终端打印每步 PASS/SKIP/FAIL 汇总。
