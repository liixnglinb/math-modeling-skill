# math-modeling-skill · 国赛数学建模论文 Skill

一个面向**全国大学生数学建模竞赛（CUMCM，本科组）**的完整工作流 Skill：从审题、数据体检、路线选择，到建模求解、数值绑定、成稿排版、独立审稿，最后打包成可直接提交的参赛材料。

它的目标不是"帮你写一篇看起来像论文的东西"，而是保证三件事：**解题正确**、**数字可复现**、**格式合规**。

## 仓库结构

```text
math-modeling-skill/
├── cumcm-paper/            # 技能本体，装进 .skills/ 即可用
│   ├── SKILL.md            # 入口：文档导航地图 + 九阶段流程
│   ├── references/         # 按阶段拆分的规则文档（建模/写作/图表/审稿/交付…）
│   ├── assets/             # layout.tex / layout_lualatex.tex 排版模板、plot_style.py、模板与示例数据
│   ├── scripts/            # env_check / workflow / paper / originality / package
│   └── agents/             # Agent 配置
└── examples/               # 流程自测夹具（教学级自编题，非解题示范）
    ├── verify.py           # 复现两篇样例论文；含摘要溢出拦截、lualatex 兜底链路、AI 披露白名单回归
    └── verify_workflow.py  # 跑通九阶段交付、stale 证据、回退与部分交付
```

## 快速开始

```bash
# 1) 环境自检：列出每项依赖状态与回退方案（缺哪一环、下一条链路是什么）
python cumcm-paper/scripts/env_check.py

# 2) 流程自测：不写论文，先确认机制能跑通
cd examples
python verify.py
python verify_workflow.py
```

真正做一道题时，按 `cumcm-paper/SKILL.md` 的九阶段推进，每阶段只读对应的 `references/` 文档，`scripts/workflow.py` 负责记录状态、运行与变更。

## 两种节奏

| | `strict`（正式赛期） | `express`（复盘 / 快速端到端） |
|---|---|---|
| 启动 | `workflow.py init --mode contest --pace strict` | `workflow.py init --mode training --pace express` |
| 过程文档 | 九阶段各自成文 | 收敛为 4 组核心产物（`model_plan.md` / `claim-evidence.md` / `claims.json` / `paper.md`+审稿记录） |
| 人工确认 | 路线、假设与模型、最终结果三处停顿 | 后置到成稿后统一复核 |
| 数值绑定 / 版式校验 / 审计 / 审稿 | 强制 | **同样强制** |

## 工具链回退

装不全也能出正式 PDF：缺 `pandoc` 就直接写带 `{{claim:id}}` 的 `paper.tex` 走 `--input-format tex`；缺 `xelatex` 自动用 `lualatex`；连 `ctex` 都没有时切到 `assets/layout_lualatex.tex`（xeCJK / luatexja + 系统字体）；缺 PyMuPDF 用 poppler 的 `pdfinfo`/`pdftotext` 校验版式。每条链路的实际选择都记在 `build/paper-audit.json` 的 `engine`、`pdf_backend` 里。

## 它凭什么可信

- **数值绑定**：正文里的每个关键数字都写成 `{{claim:编号}}`，指向 `results.json` 等产物的具体字段；`paper.py` 编译时展开并核对，改一次求解结果，全文数字同步，绑不上的直接报错。
- **论证主线**：`claim-evidence.md` 在正文前锁定 3–4 条核心主张，每条必须有证据、朴素基线、潜在质疑和回应边界；验证强制覆盖基线、消融和失效临界点。
- **独立审稿与 Rebuttal**：隔离子 Agent 按 CRITICAL/MAJOR/MINOR 编号，`rebuttal.md` 逐条登记改动与复验；未关闭的 CRITICAL/MAJOR 无法进入交付，CRITICAL 还需二次隔离复核。
- **拼版硬校验**：A4、正文 ≤ 30 页、摘要单独一页且"关键词"不越页、页脚连续、PDF 无作者信息、体积 ≤ 20 MB，以及首页标题／"摘要"／正文的三段间距和摘要页填充率（目标 85%–92%，下限 80%，>95% 提示贴底），全部脚本化检查。
- **提交红线**：匿名、AI 使用声明、MD5 一致、支撑材料与附件清单，见 `references/submission.md`。
- **内容门禁**：`scripts/quality_gate.py` 把"分析要深、图表要讲"变成可拦截的检查——空话无数字（`empty_claim_words`）、连续堆公式（`formula_wall`）、图表段落不足 100 字（`figure_no_discussion`）、问题分析里出现公式（`analysis_has_formula`）。编译与 `--check` 都会顺带跑一遍。
- **概念与引用一致性**：`consistency_check.py` 锁死 `glossary.json` 中的术语标准名，并核对孤立文献、引用断号/越界、符号登记和假设边界；术语别名会拦截交付，其余作为审稿线索。

## 写作与图表下限

- **小问六节骨架（唯一口径）**：X.1 问题分析（本质转化 + 选型权衡，必须给出朴素方法的失效反例，禁公式）→ X.2 数据预处理与基线分析 → X.3 模型建立（决策变量 → 目标函数 → 分组约束 → 模型汇总，公式三明治）→ X.4 模型求解与结果解读（求解机制 + 图表三层解读：数据锚点 / 机理归因 / 决策启示，≥120 字）→ X.5 敏感性分析 → X.6 本章小结。
- **问题分析**：禁公式、禁复述，固定"总领主线 + 逐问四要素 + 结尾图 2"。
- **图表**：按"任务→组合图型"查表（对比=箱线+散点｜误差棒，寻优=热力+等高线+星标，灵敏度=置信带+推荐线）；每张数据图必须有主数据层、参照层、洞察标注层；图例 ≥3 条自动移到图外底部。
- **流程图**：禁止 matplotlib 手绘坐标，用 `assets/flowchart_templates/tech_roadmap_template.html`（Flexbox 自动撑开卡片，`render_flowchart.py` 出 300 DPI PNG）或 `flowchart_tikz.tex`（纯 LaTeX 兜底）。

## 排版约定

对标 2026 高教社杯国奖稿（C119）的纯黑白版式：首页独立成页、不编页码，正文从 1 连续编号；标题严格三级——一级用中文数字加顿号（`一、问题重述`）居中 15pt，二三级 `5.1` / `5.2.1` 左对齐、与正文同号 12pt；正文宋体小四、西文 Times New Roman、行距 1.25、段间 0pt、全篇首行缩进两字符；图表题统一 `图 1  标题`（两空格、无冒号）；三线表五号字、表头与单元格居中、超宽表头用 `\makecell` 折行；词汇表式的符号表锁在 `四、符号说明` 正下方、一行一个符号。无系统字体时退回 Fandol，无 ctex 时由 `layout_lualatex.tex` 提供同一套版式。

写作时**必须有两张图**：`一、问题重述` 的场景示意图（图 1）与 `二、问题分析` 结尾的总技术路线图（图 2）。

## 环境要求

Python 3.10+ 是硬性要求；排版与校验走回退链，**任意一条能通即可**：Pandoc 或手写 `.tex`、XeLaTeX 或 LuaLaTeX（CTeX 可选）、PyMuPDF 或 poppler。流程图优先用 HTML/CSS 模板，需要本机有 Edge/Chrome（无头渲染），没有就用 TikZ 兜底。求解代码按题目另装 numpy / scipy / matplotlib 等。详见 `cumcm-paper/references/delivery.md`。

## 免责说明

本仓库只提供流程、规范与脚本，不提供任何赛题的答案。正式参赛须遵守当届竞赛章程：核心建模与分析由参赛队主导，AI 参与部分须如实披露并人工核验。
