# 流程自测夹具（非解题示范）

本目录的 forecasting、optimization 两个样例是**流程自测夹具**，唯一用途是验证九阶段工作流、数值绑定、回退与一致性审计能跑通：

- `verify.py`：复现两篇样例论文，并验证缺件、不可行、数字变动、本地重复等可观察行为；另含摘要溢出拦截、版式探针、内容门禁四条、术语/文献/符号/假设静态检查、**裸数字扫描防误杀（年份/编号/常数/题给设定）**、**两份版式头二三级标题样式一致性**、**flowchart_backend 探测**、LuaLaTeX 兜底链路、AI 披露白名单。
- `verify_workflow.py`：在临时目录里完整跑通九阶段交付、`claim-evidence.md` 强制蓝图、未关闭 CRITICAL/MAJOR 阻断与 CRITICAL 二次隔离复核、stale 证据、回退与部分交付；另含 **express 四核心产物端到端**（`model_plan.md` 缺消融记录时 `complete 5` 被拦截）。

```text
python verify.py
python verify_workflow.py
```

运行前先用 `python ../cumcm-paper/scripts/env_check.py` 自检；本目录求解代码另需 `requirements.txt` 里的依赖。

**这两个样例的题目是教学级自编题，不代表本 Skill 的建模难度上限，也不作为写作或解法的范本。** 训练与实战请直接使用本科组真题，按 `../cumcm-paper/SKILL.md` 的九阶段完整跑通一篇论文。
