<div align="center">

<img src=".github/assets/banner.jpg" alt="math-modeling-skill banner" width="100%">

# 📐 math-modeling-skill

**全国大学生数学建模竞赛（CUMCM · 本科组）论文全流程 Skill**

从审题到可提交 PDF —— 让每一步都有据可查

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](#-环境要求)
[![TeX](https://img.shields.io/badge/TeX%20Live-XeLaTeX%20%7C%20LuaLaTeX-008080?style=flat-square&logo=latex&logoColor=white)](#-工具链回退)
[![CUMCM](https://img.shields.io/badge/CUMCM-本科组-B22222?style=flat-square)](https://www.mcm.edu.cn/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-555?style=flat-square)](#-环境要求)
[![Workflow](https://img.shields.io/badge/九阶段-strict%20%7C%20express-1F6FEB?style=flat-square)](#️-两种节奏)

[🚀 快速开始](#-快速开始) · [⚖️ 两种节奏](#️-两种节奏) · [🛡️ 凭什么可信](#️-它凭什么可信) · [✍️ 写作与图表](#️-写作与图表下限) · [📄 排版约定](#-排版约定) · [🧰 环境要求](#-环境要求)

</div>

---

## ✨ 这是什么

一个面向 **CUMCM 本科组**的完整工作流 Skill：从审题、数据体检、路线选择，到建模求解、数值绑定、成稿排版、独立审稿，最后打包成可直接提交的参赛材料。

它的目标不是"帮你写一篇看起来像论文的东西"，而是保证三件事：

| 🎯 解题正确 | 🔢 数字可复现 | 📏 格式合规 |
|:---:|:---:|:---:|
| 基线先行 · 痛点升维 · 消融验收 | 每个关键数字绑定求解产物 | 对标国奖稿版式 · 脚本硬校验 |

## 🗂️ 仓库结构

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

## 🚀 快速开始

```bash
# 1) 环境自检：列出每项依赖状态与回退方案（缺哪一环、下一条链路是什么）
python cumcm-paper/scripts/env_check.py

# 2) 流程自测：不写论文，先确认机制能跑通
cd examples
python verify.py
python verify_workflow.py
```

真正做一道题时，按 `cumcm-paper/SKILL.md` 的**九阶段**推进：每阶段只读对应的 `references/` 文档，`scripts/workflow.py` 负责记录状态、运行与变更。

## ⚖️ 两种节奏

| | 🏁 `strict`（正式赛期） | ⚡ `express`（复盘 / 快速端到端） |
|---|---|---|
| **启动** | `workflow.py init --mode contest --pace strict` | `workflow.py init --mode training --pace express` |
| **过程文档** | 九阶段各自成文 | 收敛为 4 组核心产物：`model_plan.md` / `claim-evidence.md` / `claims.json` / `paper.md`+审稿记录 |
| **人工确认** | 路线、假设与模型、最终结果三处停顿 | 后置到成稿后统一复核 |
| **数值绑定 / 版式校验 / 审计 / 审稿** | ✅ 强制 | ✅ **同样强制** |

> ⚡ express 只省文档搬运，**不省任何一条底线**。

## 🔗 工具链回退

装不全也能出正式 PDF —— 每条链路的实际选择都记在 `build/paper-audit.json` 里：

| 缺什么 | 自动回退到 |
|---|---|
| `pandoc` | 手写带 `{{claim:id}}` 的 `paper.tex`，走 `--input-format tex` 直通 |
| `xelatex` | `lualatex` |
| `ctex` | `assets/layout_lualatex.tex`（luatexja / xeCJK / babel 中文兜底 + 系统字体） |
| `titlesec` / `needspace` | 版式头内置 `\@startsection` 兜底与条件加载，精简 TeX 镜像照样编译 |
| PyMuPDF | poppler 的 `pdfinfo` / `pdftotext` 校验版式 |
| 无头浏览器 | TikZ 流程图模板（`flowchart_tikz.tex`），禁止在线装依赖 |

## 🛡️ 它凭什么可信

| 机制 | 做什么 | 谁把关 |
|---|---|---|
| 🔢 **数值绑定** | 正文每个关键数字写成 `{{claim:编号}}`，指向 `results.json` 具体字段；改一次求解结果，全文数字同步，绑不上直接报错 | `paper.py` |
| 🧭 **论证主线** | 正文前锁定 3–4 条核心主张，每条必须有证据、朴素基线、潜在质疑和回应边界；验证强制覆盖基线、消融、失效临界点 | `claim-evidence.md` + `workflow.py` |
| 🧑‍⚖️ **独立审稿与 Rebuttal** | 隔离子 Agent 按 CRITICAL / MAJOR / MINOR 编号，逐条登记改动与复验；未关闭的 CRITICAL / MAJOR 无法交付，CRITICAL 还需二次隔离复核 | `review.md` + `rebuttal.md` |
| 📏 **拼版硬校验** | A4、**正文 ≤ 20 页**、摘要单独一页且"关键词"不越页、页脚连续、PDF 无作者信息、体积 ≤ 20 MB、首页三段间距与摘要填充率（目标 85%–92%）、无目录页/首页页码、AI 声明与文献引用、图表题无冒号 | `paper.py --check` |
| 🚦 **内容门禁** | 空话无数字、连续堆公式、图表段落不足 100 字、问题分析里出现公式，一律可拦截 | `quality_gate.py` |
| 🔤 **概念与引用一致性** | 术语标准名锁死、孤立文献、引用断号/越界、符号登记、假设边界复核；术语别名拦截交付 | `consistency_check.py` |
| 📦 **提交核验** | 匿名与 AI 使用声明、实际 ZIP 完整性、附录索引及最终文件 MD5 | `package.py`、`verify_submission.py` |

## ✍️ 写作与图表下限

**小问六节骨架（唯一口径）**：

```text
X.1 问题分析 ──→ X.2 数据与基线 ──→ X.3 模型建立 ──→ X.4 求解与结果 ──→ X.5 敏感性 ──→ X.6 小结
 本质转化+选型权衡    清洗口径+基线数字    决策变量→目标→约束→汇总   机制+图表三层解读     参数扰动      三到五句
 （禁公式，给失效反例）  （绑定 claim）     （公式三明治）          （≥120 字）        （不可缺失）   （不复述摘要）
```

- **问题分析**：禁公式、禁复述，固定"总领主线 + 逐问四要素 + 结尾图 2"。
- **图表**。按要展示的差异、流向或权衡选择图型。以图代替表时保留关键精确数字，逐页检查标注与正文引用。
- **流程图**：禁止 matplotlib 手绘坐标，用 `tech_roadmap_template.html`（Flexbox 自动撑开卡片，`render_flowchart.py` 出 300 DPI PNG）或 `flowchart_tikz.tex`（纯 LaTeX 兜底）。
- **两张必备图**：`一、问题重述` 的场景示意图（图 1）+ `二、问题分析` 结尾的三栏总技术路线图（图 2），编号连续不许跳号。

## 📄 排版约定

对标 2026 高教社杯国奖稿（C119）的**纯黑白学术版式**：

<details>
<summary><b>展开查看完整版式规范</b></summary>

- **首页**：独立成页、不编页码；正文从 1 连续编号。题目黑体三号 16pt，"摘　要"同为三号 16pt 加粗、字间空一格、段前段后各 1 行。
- **三级标题**。一级黑体 15pt 居中，顿号后留 0.25em，段前后各 9pt。二三级 `5.1` / `5.2.1` 用 12pt 黑体左对齐，段前后各 6pt。
- **正文**：宋体小四、西文 Times New Roman、**单倍行距**、段间 0pt、全篇首行缩进两字符；正文（不含摘要与附录）**≤ 20 页**。
- **图表题**。保留编号和名称，采用五号宋体与 Times New Roman 加粗居中。图题在下、表题在上，来源和单位写在相邻说明或标签。
- **附录**。附录 1 用两列无内线清单列出文件名及用途，代码续页沿用编号和简介并封闭底边。
- **三线表**：五号字、表头与单元格居中；直通模式超宽表头用 `\makecell` 折行 + 首列显式宽度。
- **符号表**：固定三列（符号 / 符号意义 / 备注·单位），锁在 `四、符号说明` 正下方，符号列 Times New Roman 斜体，一行一个符号。
- **字体回退**：无系统字体退回 Fandol；无 ctex 时由 `layout_lualatex.tex` 提供同一套版式。

</details>

## 🧰 环境要求

**Python 3.10+ 是硬性要求**；其余走回退链，任意一条能通即可：

| 环节 | 首选 | 回退 |
|---|---|---|
| 排版入口 | Pandoc | 手写 `.tex` 直通 |
| 编译引擎 | XeLaTeX + CTeX | LuaLaTeX（luatexja / babel 兜底） |
| 版式校验 | PyMuPDF | poppler |
| 流程图渲染 | Edge / Chrome 无头 | TikZ 模板 |

求解代码按题目另装 `numpy` / `scipy` / `matplotlib` 等。详见 `cumcm-paper/references/delivery.md`。

## ⚠️ 免责说明

> 本仓库只提供**流程、规范与脚本**，不提供任何赛题的答案。正式参赛须遵守当届竞赛章程：核心建模与分析由参赛队主导，AI 参与部分须如实披露并人工核验。

---

<div align="center">

**如果这套流程帮到了你的队伍，欢迎 ⭐ Star 支持一下**

</div>
