# 阶段契约与回退

以下路径相对用户的项目目录。用 `scripts/workflow.py` 管理新建的完整项目，目录建议为 `data/`、`src/`、`results/`、`figures/`、`logs/`。阅读既有论文或只做单项时，可利用已有文件直接审查，缺失的上游证据注明待核验。

| 阶段 | 输入 | 固定产物 | 验收 |
|---|---|---|---|
| 1 审题 | 原题与附件，或多题原材料 | `problem.md` | 给背景、研究对象、附件清单和候选。定题后用 `## Q1 题意摘要` 等稳定标题登记全部小问，列输入、输出、约束、难点、隐含条件和依赖。**逐条通过 [审题审核点](modeling.md)**（交付物形态、约束穷尽、名词落地、题眼、复述检验等），审偏了不要进入下一步。评分点只作可验证的推测。 |
| 2 数据与文献 | `problem.md`、原附件及适用公共资料 | `data.md` | 文件及字段、量纲、时间范围、缺件、清洗决定和可核查的出处齐备。原始数据保留。 |
| 3 路线与模型 | 题面、候选题、数据与方法证据 | `routes.md`、`assumptions.md`、`symbols.md`、`model.md` | 比较 2 至 3 条实质不同的可行路线，或说明可比较的路线为何不足。**正确与可解优先于创新**；逐条列可解性、数据、成本及（如有的）创新点。**逐条通过 [路线审核点](modeling.md)，并先做小规模试算验证路线可行再铺开**。关键假设有理由和作用位置；符号含意义、单位、范围及参数对应。先确认路线，再确认关键假设与模型。若改题，回到阶段 1 和 2 更新材料。 |
| 4 求解与复现 | 通过阶段 3 的设计、可用数据 | `execution.md`、实际使用的代码、日志、结果与图表 | 记录确切依赖、参数、种子（适用时）、运行入口、运行 ID 和证据。代码必须运行。纯推导写出核算过程，失败或缺件保留具体状态。 |
| 5 验证与回退 | 设计、实际求解输出 | `validation.md` | 逐问列适用的基线、边界、误差与扰动，说明通过依据、失败原因和影响范围。发现问题按责任阶段回退并重跑；无从验证的标为待核验或受限。 |
| 6 逐问闭环 | 题面、模型、运行与验证 | `coverage.json`、生成的 `coverage.md` | 逐问回答、解释、核对前后问衔接；每问关联模型、代码或推导、结果、图表和论文节。完整结论只来自已验证的小问。 |
| 7 写作 | 逐问闭环与验证材料 | `paper.md`、`claims.json` | 正文先写，摘要最后写，行文遵循 [行文指引](writing.md)。覆盖表对应唯一可定位的正文标题。摘要量值在正文沿用同一数值绑定。部分稿明确说明欠缺。 |
| 8 审计与审稿 | 源稿、闭环、运行证据 | `audit.json`、`review.md` | 自动检查小问、证据、引用的结果版本和数值绑定，并列出图表标注、摘要手写数字等待核对线索。独立 reviewer 在**隔离的子 Agent 上下文**中核验公式与代码、图表口径、推理逻辑、假设合理性等，阻塞问题修改并重审。见 [审稿指引](review.md)。 |
| 9 原创性与交付 | 经审计、独立审阅和人工确认的稿件 | `build/paper.pdf`、`build/paper-audit.json`、`originality.json`、`delivery.md` 及复现材料 | 再核对当届规则、匿名、AI 声明、版本、实际查重范围和编译结果；交付说明列出文件、复跑命令、验证范围、待核验项与部分结果。 |

## 使用命令

启动项目前先运行 `python scripts/env_check.py` 做环境自检，让 Agent 提前解决依赖问题（见 [交付](delivery.md)）。工具栏会用回退链，不必因为缺一个工具就退回纯 Markdown：缺 pandoc 就写 `paper.tex` 走 `--input-format tex`，缺 xelatex 自动用 lualatex，缺 PyMuPDF 用 poppler 校验。

```text
python scripts/workflow.py --root 项目 init --mode training
python scripts/workflow.py --root 项目 status
python scripts/workflow.py --root 项目 complete 1
python scripts/workflow.py --root 项目 confirm route --record "记录实际团队决定及依据"
python scripts/workflow.py --root 项目 confirm assumptions --record "记录实际团队核验"
python scripts/workflow.py --root 项目 run --id solve-01 --input src/solve.py --input data/input.csv --output results/metrics.json -- python src/solve.py
python scripts/workflow.py --root 项目 complete 4 --run solve-01
python scripts/workflow.py --root 项目 rollback 3 --reason "验证发现关键边界条件与题意不符"
python scripts/workflow.py --root 项目 coverage
python scripts/workflow.py --root 项目 audit
python scripts/workflow.py --root 项目 confirm results --record "记录团队确认的版本、结果及保留限制"
```

`init --mode contest` 用于正式参赛辅助项目。`complete N` 保存指定阶段的文件指纹；必要时用可重复的 `--watch 文件` 一起记录实际依赖。例如阶段 1 记录原题，阶段 2 记录附件，阶段 5 记录验证代码或中间结果。状态保存在 `workflow-state.json`，接手时先运行 `status`。人工确认同时绑定被确认文件，修改后需要重新核对。正式赛期按规则由参赛队主导、确认并逐项人工核验核心内容。

### 节奏参数 `--pace`（默认 strict）

| | `strict` | `express` |
|---|---|---|
| 启动 | `init --mode contest`（或 `--pace strict`） | `init --mode training --pace express` |
| 阶段 1–3 产物 | `problem.md`、`data.md`、`routes.md` + `assumptions.md` + `symbols.md` + `model.md` | 合并为一份 `brief.md`（题面、小问清单、数据体检、路线、假设符号都在里面） |
| 确认门 | 阶段 3 前必须 `confirm route` + `confirm assumptions`，阶段 9 前 `confirm results` | 跳过中途确认，成稿后统一复核（`status` 里仍能看出哪些门没过） |
| 阶段 4 起 | 同左 | 同左，不放松 |

快跑模式只合并过程文档、后置人工确认；`complete 4/5` 的运行证据、阶段 6 的逐问覆盖、阶段 7 的数值绑定、阶段 8 的审计与独立审稿、阶段 9 的交付校验，一律与 strict 相同。缺 `brief.md` 里的小问清单时 `complete 1` 直接报错。

```text
python scripts/workflow.py --root 项目 init --mode training --pace express
python scripts/workflow.py --root 项目 complete 1     # 认 brief.md
python scripts/workflow.py --root 项目 complete 2     # 同一个 brief.md
python scripts/workflow.py --root 项目 complete 3     # 不再阻塞在 route/assumptions
```

每次 `run` 使用新的 ID，记录真正运行的命令、输入/输出指纹、返回码和 `logs/` 下的日志。声明的结果文件应由本次运行重新生成。若已有旧输出，脚本先保留旧版，运行失败时恢复原文件并归档已写出的失败结果。求解正确性仍用独立验证证明。分阶段或多问可以登记多次运行，`complete 4` 可重复传 `--run`。无程序的完整推导用 `complete 4 --derivation-only`，在 `execution.md` 写清推导文件和核算方法。数据暂缺或失败时，从求解或验证阶段起可用 `--partial --note 原因` 记录部分完成，并在逐问表里逐项注明原因。部分状态会延续到交付，恢复后重新验收相关阶段。确认最终结果前先用 `complete 8` 登记独立审稿。

## 回退与部分成果

- 偏离题意，回到 1。字段、来源、时间口径或样本不足，回到 2。模型、假设、符号或方法不适用，回到 3。实现、参数、运行或结果错误，回到 4。检验不足，回到 5。
- `rollback` 记录原因并将相应阶段和下游标为待重审，保留已有文件。核对哪些小问实际受影响，只修改和重跑必要工作。记录未受影响的证据为何可继续使用，更新相关结论、图表、摘要和审计。输入版本发生变化时，状态也会自动显示失效。
- 无法补齐证据时记录具体阻塞和可成立的结论，输出部分成果。未验证的数值或结论保留为待验证，部分稿在摘要、逐问表和交付说明中均标清。独立审稿或人工确认待办时可以提供工作稿。

## 逐问覆盖与数字绑定

`coverage.json` 是生成 `coverage.md` 和审计的结构化输入。用 [覆盖表例子](../assets/coverage.example.json) 作为字段参考。`id` 匹配 `problem.md` 中的 Q1 等编号；`status` 取 `verified`、`limited`、`unanswered`。对于后两类，`limitation` 写原因和可确定的边界。`section` 写声明该问答案或限制的完整正文 Markdown 标题。`claims` 列该问实际使用的关键数字 ID，`abstract_claims` 列其中进入摘要的 ID。

`method` 使用 `code` 或 `derivation`。计算结果的 `code` 路径须是相应运行已登记的输入，引用的机器结果和图表须是所列 `runs` 产生的输出。纯推导须关联推导文件和验证证据。`model`、`validation` 可用 `文件.md#小节`；跨问依赖及解释写进 `answer` 或验证说明。`unanswered` 保留正文限制说明，可省略模型和运行。

`audit` 校验小问完整性、运行版本、覆盖表和正文对应、绑定数值的来源及摘要与正文关系。用 `![图注](figures/name.pdf)` 引用本地图，路径有空格时写 `<路径>`。常规内联引用会加入审计指纹；其他引用形式使用 `complete 7 --watch 文件` 补录。原理图、题给图片和计算图都要标清各自来源。已编译论文另用 `paper.py --check` 复核源稿、结果绑定、编译所用项目文件和成品版本。公式本身的数学正确性、图和结果口径、人工结论及未经绑定的手写数字仍需要独立审稿。
