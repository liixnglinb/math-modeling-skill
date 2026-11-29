# GitHub 单项模块调研

2026-11-21 核对。每行按可独立使用的能力选型。固定版本的链接用于核实指令和许可，按需阅读对应技能；本 Skill 的日常运行不依赖外部 Skill 安装。

| 模块 | 可用的单项 Skill / 工具 | 本项目采用 |
|---|---|---|
| 审题拆解 | K-Dense [framing-research-questions](https://github.com/K-Dense-AI/science-superpowers/blob/0374bdf82c2372bdf1667e3c762146c3a29215f5/skills/framing-research-questions/SKILL.md) | 参考拆分问题、定义可测量指标和确认回答标准的方法。将它应用于本科组逐问审题表，明确输出、约束和跨问依赖。 |
| 数据与文献 | MIT [exploratory-data-analysis](https://github.com/K-Dense-AI/scientific-agent-skills/blob/ec59a29a03d5c40f73ab40878df04860bc00e876/skills/exploratory-data-analysis/SKILL.md) 与 [citation-management](https://github.com/K-Dense-AI/scientific-agent-skills/blob/ec59a29a03d5c40f73ab40878df04860bc00e876/skills/citation-management/SKILL.md) | 可独立用于表格 EDA 与出处核验；采用来源、清洗影响、数据泄漏检查，按收到的附件类型选工具。 |
| 模型选择 | MIT [operations-research](https://github.com/ShayanDarabi/operations-research-skill/tree/32a4b8e1cadf0ac9a6b596a62672d9090b513080) 与 BSD-3-Clause [choosing-a-forecaster](https://github.com/skforecast/skforecast/blob/99b846b3dcb66eade9e4d7fe30e9de21be7270fe/skills/choosing-a-forecaster/SKILL.md) | 优化、预测分别有可单用的选型指引。模型跨题型的选择逻辑保存在本 Skill。 |
| 编程求解 | MIT [open-source-solvers](https://github.com/hajibabaie/combinatorial-optimization-skills/blob/8b67011dbaa54809a67af6c77c06809bfadc44d1/skills/open-source-solvers/SKILL.md) | 可独立查求解器和接口；优化样例使用 SciPy HiGHS，记录可行性与求解状态。 |
| 验证与敏感性 | BSD-3-Clause [backtesting-configuration](https://github.com/skforecast/skforecast/blob/99b846b3dcb66eade9e4d7fe30e9de21be7270fe/skills/backtesting-configuration/SKILL.md)，MIT [SALib](https://github.com/SALib/SALib) | 时间切分、预测跨度和扩展窗口来自回测指导；SALib 是按需调用的敏感性工具，样例用可解释且可独立核算的情景扰动。 |
| 写作与制图 | MIT [scientific-writing](https://github.com/K-Dense-AI/scientific-agent-skills/blob/ec59a29a03d5c40f73ab40878df04860bc00e876/skills/scientific-writing/SKILL.md) 与 [matplotlib](https://github.com/K-Dense-AI/scientific-agent-skills/blob/ec59a29a03d5c40f73ab40878df04860bc00e876/skills/matplotlib/SKILL.md) | 可单独读写作、数据制图模块；采用证据绑定和数据驱动图表，论文结构按赛题组织。 |
| 审稿与交付 | MIT [peer-review](https://github.com/K-Dense-AI/scientific-agent-skills/blob/ec59a29a03d5c40f73ab40878df04860bc00e876/skills/peer-review/SKILL.md)、[Anthropic PDF Skill](https://github.com/anthropics/skills/blob/e4bb5d960d87126ff3b3a8af1a104b7db67560ba/skills/pdf/SKILL.md) | 可用于证据与 PDF 审阅。用现有 Pandoc/CTeX 编译，自建数值复核和结构检查。 |
| 国赛格式与 AI 声明 | [CUMCMThesis](https://github.com/latexstudio/CUMCMThesis/tree/38d1f216bec3c9ffffb7dd09bf6b6c54f486b130) 是社区排版工具；规则以 [国赛组委会](https://www.mcm.edu.cn/) 为准 | 可参考社区版式，自有模板及规范检查覆盖数字绑定和摘要、正文分页。披露使用官方规则及团队实录。 |
| 查重和 AIGC | [copydetect](https://github.com/blingenf/copydetect) 面向代码；Apache-2.0 [YuchuanTian/AIGC_text_detector](https://github.com/YuchuanTian/AIGC_text_detector/tree/c745a14bc522e60e433bb94f2fea535f4824981c) 为论文作者的项目，发布链接包含中文 Zh-v3 | 正文使用本地中文字符连续匹配脚本；本地 AIGC 使用作者发布的 Zh-v3 模型系列，权重校验及标签定义见 [原创性审查](originality.md)。 |

对照过 [Gx664/AIGC](https://github.com/Gx664/AIGC)，其应用为 PolyForm Noncommercial 许可且集成了本流程用不到的功能，因此未引入其应用或改写功能。中文 AIGC 适用范围与使用方法见 [原创性审查](originality.md)。
