# 流程自测夹具（非解题示范）

本目录的 forecasting、optimization 两个样例是**流程自测夹具**，唯一用途是验证九阶段工作流、数值绑定、回退与一致性审计能跑通：

- `verify.py`：复现两篇样例论文，并验证缺件、不可行、数字变动、本地重复等可观察行为；另含摘要溢出拦截、版式探针（中文编号一级标题居中、符号表一行多符号告警、宽表 5 个 `c` 列告警）、**内容门禁四条**（空话无数字、公式墙、图表缺解读、问题分析带公式）、LuaLaTeX 兜底链路、AI 披露白名单。
- `verify_workflow.py`：在临时目录里完整跑通九阶段交付、stale 证据、回退与部分交付。

```text
python verify.py
python verify_workflow.py
```

运行前先用 `python ../cumcm-paper/scripts/env_check.py` 自检；本目录求解代码另需 `requirements.txt` 里的依赖。

**这两个样例的题目是教学级自编题，不代表本 Skill 的建模难度上限，也不作为写作或解法的范本。** 训练与实战请直接使用本科组真题，按 `../cumcm-paper/SKILL.md` 的九阶段完整跑通一篇论文。
