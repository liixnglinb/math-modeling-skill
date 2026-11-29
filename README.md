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
| 过程文档 | 九阶段各自成文 | 前四步合并成一份 `brief.md` |
| 人工确认 | 路线、假设与模型、最终结果三处停顿 | 后置到成稿后统一复核 |
| 数值绑定 / 版式校验 / 审计 / 审稿 | 强制 | **同样强制** |

## 工具链回退

装不全也能出正式 PDF：缺 `pandoc` 就直接写带 `{{claim:id}}` 的 `paper.tex` 走 `--input-format tex`；缺 `xelatex` 自动用 `lualatex`；连 `ctex` 都没有时切到 `assets/layout_lualatex.tex`（xeCJK / luatexja + 系统字体）；缺 PyMuPDF 用 poppler 的 `pdfinfo`/`pdftotext` 校验版式。每条链路的实际选择都记在 `build/paper-audit.json` 的 `engine`、`pdf_backend` 里。

## 它凭什么可信

- **数值绑定**：正文里的每个关键数字都写成 `{{claim:编号}}`，指向 `results.json` 等产物的具体字段；`paper.py` 编译时展开并核对，改一次求解结果，全文数字同步，绑不上的直接报错。
- **独立审稿**：`review.md` 规定用隔离子 Agent 复核，最高优先级是"审题与路线有没有选偏"，而不是措辞。
- **拼版硬校验**：A4、正文 ≤ 30 页、摘要单独一页且"关键词"不越页、页脚连续、PDF 无作者信息、体积 ≤ 20 MB，以及首页标题／"摘要"／正文的三段间距和摘要页填充率（目标 85%–92%，下限 80%，>95% 提示贴底），全部脚本化检查。
- **提交红线**：匿名、AI 使用声明、MD5 一致、支撑材料与附件清单，见 `references/submission.md`。

## 排版约定

正文宋体小四、标题黑体（`fontset=windows`，无系统字体时退回 Fandol）；全篇首行缩进两字符、段间不留空行；三线表左右线顶满版心、表头与单元格居中；图表题居中加粗；摘要页按国赛一等奖稿实测标定了标题、摘要、正文的三段间距。

## 环境要求

Python 3.10+ 是硬性要求；排版与校验走回退链，**任意一条能通即可**：Pandoc 或手写 `.tex`、XeLaTeX 或 LuaLaTeX（CTeX 可选）、PyMuPDF 或 poppler。求解代码按题目另装 numpy / scipy / matplotlib 等。详见 `cumcm-paper/references/delivery.md`。

## 免责说明

本仓库只提供流程、规范与脚本，不提供任何赛题的答案。正式参赛须遵守当届竞赛章程：核心建模与分析由参赛队主导，AI 参与部分须如实披露并人工核验。
