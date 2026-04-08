# DeepResearch 多跳强约束助手实施方案（脱离 learning）

## 1. Summary
- 目标：从零在当前仓库实现一个面向“复杂多跳、强约束、易歧义”问题的 DeepResearch 助手，答案输出精简明确（通常是人名/机构名/数字），不附加解释。
- 核心约束：
  - 全流程硬时限 `<= 10 分钟`（600 秒）。
  - ReAct 主流程动作严格只有 3 类：`answer`、`search`、`read`。
  - 架构必须可扩展，后续可单独优化各节点 prompt，不改主框架。
  - 完全不依赖 `learning` 目录的代码与结构。
- 已确认决策：
  - 技术形态：`Python + CLI`。
  - 缓存：`内存 + 本地文件` 两层缓存（query/url）。
  - 网页总结：默认单次聚合总结，可按配置切换为两阶段模式。
  - 总结职责：网页总结 Agent 仅产出 `facts`，冲突与候选答案由主 ReAct agent 基于全局状态生成。
  - 强制回答触发：剩余时间 `<= 60 秒`。
  - URL 选择：`规则过滤 + LLM 打分`。
  - 上下文：结构化摘要，但保留历史多轮关键信息（不是只保留近一轮）。
  - 答案容错：合法性失败后允许一次轻量重写。

## 2. Current State Analysis（基于仓库勘探）
- 当前仓库可见文件极少，已确认：
  - `data/data_stage_1.jsonl`：包含 100 条高难问题与标准答案，覆盖中英文、实体名/数字等目标输出形态。
  - `.trae/documents/deepresearch_react_implementation_plan.md`：历史草案，包含“基于 learning”的路径，不满足本次“完全脱离 learning”的约束。
- 当前仓库不存在可复用主程序代码（未发现 `src/`、`main.py` 等实现文件），因此本次方案按“全新搭建”设计。
- 风险与机会：
  - 风险：从零搭建若接口不先定型，后续迭代容易返工。
  - 机会：可一次性定义稳定的模块边界、状态结构和日志协议。

## 3. Proposed Changes（决策完成版）

### 3.1 目录与文件落地（全部新建）
- `src/deepresearch/cli.py`
  - 单题与批量入口。
  - 参数：`--question`、`--dataset`、`--sample-size`、`--sample-seed`、`--ids`、`--timeout-seconds`、`--max-rounds`、`--output-dir`。
- `src/deepresearch/orchestrator/react_orchestrator.py`
  - ReAct 主编排器（只调度 3 种动作 + 超时强制收敛）。
- `src/deepresearch/agents/react_planner_agent.py`
  - 决定下一动作：`answer | search | read`。
- `src/deepresearch/agents/web_summarizer_agent.py`
  - 网页摘要与证据化提取（默认单次聚合，可切两阶段）。
- `src/deepresearch/agents/force_answer_agent.py`
  - 时间临界时基于现有证据给出唯一答案。
- `src/deepresearch/state/schema.py`
  - 定义全局状态、轮次轨迹、事实与证据结构。
- `src/deepresearch/state/context_builder.py`
  - 将“全量状态”压缩为可控上下文（保留历史多轮关键信息）。
- `src/deepresearch/tools/search_client.py`
  - 搜索接口与回退链。
- `src/deepresearch/tools/reader_client.py`
  - 网页读取接口与回退链。
- `src/deepresearch/cache/cache_store.py`
  - query/url 两层缓存与持久化（首版不做 summary 缓存，避免与 url 缓存语义重叠）。
- `src/deepresearch/validation/answer_validator.py`
  - 答案格式约束、正则校验、修复与一次重写。
- `src/deepresearch/logging/json_logger.py`
  - 结构化日志事件输出。
- `src/deepresearch/eval/evaluator.py`
  - 对 `data/data_stage_1.jsonl` 执行抽样或全量评测并统计指标。
- `src/deepresearch/config/settings.py`
  - 预算、并发、回退、阈值、日志级别等统一配置。
- `prompts/react_planner.md`
- `prompts/web_summarizer.md`
- `prompts/force_answer.md`

### 3.2 ReAct 主循环与动作约束
- 输入上下文由 5 块构成：
  - 原始问题；
  - 历史多轮结构化摘要（保留关键 think/act/observe，不保留冗余全文）；
  - 已确认事实集；
  - 未解决冲突/错误反馈；
  - 剩余预算。
- 动作定义（固定）：
  - `answer`：证据闭环后直接回答。
  - `search`：生成多个互补 query，调用搜索工具并返回候选 URL。
  - `read`：从历史候选 URL 池中选取若干 URL 并触发网页阅读（阅读后的信息整理由网页总结 Agent 完成）。
- 循环终止条件：
  - 输出合法答案；
  - 达到最大轮次；
  - 剩余时间 `<= 60 秒`，触发强制回答收敛。

### 3.3 状态结构与结构化输出契约
- `GlobalState`（核心字段）：
  - `question`、`start_ts`、`deadline_ts`、`round_index`；
  - `global_facts`（跨轮累计事实主表）；
  - `global_candidate_answers`（跨轮累计候选答案主表）；
  - `global_next_gaps`（跨轮未解决问题主表）；
  - `url_pool`（历史搜索 URL 池，含打分与处理状态）；
  - `confirmed_facts`（事实、证据 URL、置信度、来源轮次）；
  - `conflicts`（冲突事实对、冲突原因、待解状态）；
  - `answer_candidates`（候选答案及来源证据）；
  - `error_observations`（解析失败、重复 query、工具异常等）。
- `RoundTrace`：
  - `think`、`act`、`act_input`、`observe`、`latency_ms`、`status`。
- Planner 输出 JSON（严格校验）：
  - `think`：本轮结构化思考（精简，要求可解析）
  - `action`：`answer | search | read`
  - `action_input`：与 action 对齐的参数
  - 约束：`action=answer` 时 `action_input` 为最终答案字符串；`action=search` 时为 query 列表；`action=read` 时为待阅读 URL 列表。
  - `think` 结构要求：至少包含 `new_facts`、`conflicts_detected`、`candidate_answers`、`next_gap`，便于主 ReAct agent 回填全局状态。
- 轮次态与全局态（主函数维护）：
  - 每轮 `think.new_facts`、`think.conflicts_detected`、`think.candidate_answers`、`think.next_gap` 先写入 `RoundTrace`（轮次独立）。
  - 同一轮结束后由 orchestrator 执行 merge/reduce：
    - `new_facts` 合并到 `global_facts`（按标准化 fact 去重，保留最高置信证据链）；
    - `candidate_answers` 合并到 `global_candidate_answers`（同名累积分并记录来源轮次）；
    - `conflicts_detected` 写入 `conflicts` 并标记是否已解决；
    - `next_gap` 合并到 `global_next_gaps`（去重后用于下一轮检索方向）。
  - 下一轮 planner 输入读取的是全局态摘要，而不是只看上一轮产物。
- Summarizer 输出 JSON（严格校验）：
  - `facts[]`：`fact_text`、`evidence_urls[]`、`confidence`、`supports_question_part`
  - 约束：网页总结 Agent 只输出事实，不输出 `conflicts` 与 `candidate_answers`，避免其在上下文不完整时做高层推断。
- Force Answer 输出 JSON：
  - `final_answer`
  - `supporting_facts[]`
  - `risk_flag`（低/中/高）

### 3.4 历史信息保留与上下文压缩策略
- 原则：`状态全量保留` + `提示词输入压缩`。
- 全量层（机器可读）：
  - 持久保存所有轮次结构化轨迹与证据，不丢失历史。
- 压缩层（喂给 LLM）：
  - 保留“历史多轮关键事件”，采用“分层摘要”而非仅最近一轮：
    - 最近 `K` 轮（如 3-5）保留高细节；
    - 更早轮次保留关键决策与关键证据摘要；
    - 永久保留：高置信事实、冲突点、错误模式、未解决缺口。
- 触发压缩条件：
  - token 预算接近阈值时，优先压缩低价值轨迹，不压缩证据事实。

### 3.5 搜索、阅读、总结的执行策略
- `search`：
  - Planner 生成 2-4 个互补 query（人物/机构/时间/地理维度交叉）。
  - 搜索结果先规则过滤（去重、域名黑名单、低相关摘要剔除），再 LLM 打分排序。
- `read`：
  - 从 URL 池按分数、域名多样性、新信息潜力选 Top-N。
  - 并发读取网页，失败回退链：
    - 主读取失败 -> 备读取；
    - 仍失败 -> 记录错误并跳过。
- 网页总结 Agent（独立节点）：
  - 默认流程：单次聚合总结（输入为本轮已读网页内容 + 搜索目标），只输出结构化事实。
  - 可扩展开关：当网页数量多或文本过长时，可启用“先逐页轻摘要再聚合”的两阶段模式；该模式属于网页总结 Agent 内部实现，不是 ReAct 新动作。
  - `conflicts` 与 `candidate_answers` 统一由主 ReAct agent 基于全局状态和每轮 `think` 结构化提取生成。

### 3.6 缓存与并发
- 两层缓存键设计：
  - query 缓存键：标准化 query 文本；
  - url 缓存键：规范化 URL；
- 持久化：
  - 本地文件（按日期滚动或单文件 KV）；
  - 进程内 LRU 加速热数据读取。
- 并发控制：
  - `asyncio` + `Semaphore`；
  - 搜索并发、网页读取并发、网页总结并发分开限流；
  - 每阶段 timeout 与全局 deadline 联动，避免尾部拖慢。

### 3.7 鲁棒性、幻觉控制、日志
- 异常 observe 机制（进入下一轮上下文）：
  - planner JSON 解析失败 -> `PLAN_PARSE_ERROR`；
  - query 与历史重复/无增益 -> `QUERY_STALE`；
  - 工具超时/失败 -> `TOOL_TIMEOUT` / `TOOL_FAILED`。
- 幻觉控制：
  - 强制结构化输出 + schema 校验；
  - 答案正则校验与归一化清洗；
  - 不合法则执行一次“只修格式不改语义”的轻量重写。
- 日志规范（JSON）：
  - 必含字段：`trace_id`、`question_id`、`round`、`node`、`action`、`latency_ms`、`status`、`error_code`、`budget_left_s`。
  - 输出用途：定位耗时瓶颈、异常节点、重复查询比例、无增益轮次比例。

## 4. Assumptions & Decisions
- Assumptions
  - 外部模型与工具 API 可访问。
  - 样例数据格式稳定（`question`、`answer` 字段存在）。
  - 首版以 CLI 为主，不做在线服务部署。
- Decisions
  - 完全脱离 `learning`，仅参考当前仓库与本计划设计。
  - 仅 3 个 Agent：
    - ReAct 主 Agent（规划/动作决策）；
    - 网页总结 Agent；
    - 强制回答 Agent。
  - ReAct 主动作固定 3 类，不新增其他动作类型。
  - 最终答案必须单值输出，不返回解释性文本。

## 5. Verification Steps
- 功能验收：
  - 单题：复杂问题可在 600 秒内给出单值答案。
  - 批量：对 `data/data_stage_1.jsonl` 支持 `sample-size` 与 `ids` 运行。
- 质量验收：
  - 统计准确率、格式合法率、超时率、空结果率。
  - 检查重复 query 比例是否逐轮下降。
- 鲁棒性验收：
  - 注入 planner 非法 JSON，确认系统可记录错误并继续下一轮。
  - 注入工具超时，确认回退链生效且不中断全局流程。
  - 构造冲突证据，确认仍能在时限内输出唯一答案。
- 性能验收：
  - 统计阶段耗时（plan/search/read/summarize/answer）。
  - 关注 P95 耗时与超时分布，保证 10 分钟约束。

## 6. Implementation Sequence（执行顺序）
1. 搭建目录骨架与配置中心（`config`、`schema`、`cli` 空实现）。
2. 实现状态对象、上下文压缩器、日志器（先打通可观测性）。
3. 接入搜索与阅读工具客户端（含回退与缓存）。
4. 实现 ReAct 主编排器与 Planner Agent 契约。
5. 实现网页总结 Agent 与证据入库（默认单次聚合，可配置两阶段）。
6. 实现答案校验器与强制回答 Agent。
7. 接入评测器，基于 `data/data_stage_1.jsonl` 做抽样验证与参数调优。
