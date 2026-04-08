# DeepResearch 多跳强约束助手落地方案（Plan）

## 1. Summary
- 目标：在现有 `learning` 基线上，重构为可扩展的 3-Agent ReAct 系统，面向复杂多跳、强约束、易歧义问题，输出“单一且精简”的最终答案（通常为实体名或数字）。
- 成功标准：
  - 单题总耗时 **<= 10 分钟**（硬约束）。
  - 必须产出单一答案（不返回 UNKNOWN，不返回多候选）。
  - 准确率优先，在时限内尽量提高命中率。
  - 支持两种运行方式：单题手动输入 + 批量抽样/多题评测（CLI）。
- 已决策关键点（来自对话）：
  - 先方案后实现；
  - 3-Agent 主从架构；
  - 双层记忆（结构化状态 + 压缩上下文）；
  - 网页总结“两段式混合”；
  - 并发模型采用 `asyncio`；
  - 结构化 JSON 日志；
  - 搜索/网页读取采用多级回退；
  - 答案校验采用任务自适应正则。

## 2. Current State Analysis
- 当前仓库根目录几乎为空，已有可复用代码位于 `../learning` 目录（即 `/mnt/d/wsl_linux/project/trae/deepresearch/learning`）。
- 现状能力（已有）：
  - 主流程 ReAct 循环：`main.py`
  - 规划/提取/验证/强制回答：`llm_service.py`
  - 搜索工具与降级（Tavily -> Serper）：`search_service.py`
  - 网页读取与降级（Jina -> 直连抓取）：`web_reader.py`
  - URL 内容缓存：`cache_manager.py`
  - 时间预算、超时、参数配置：`config.py`
- 现状主要不足（相对于本次目标）：
  - 架构仍偏单体函数流程，Agent 边界不清晰；
  - 状态对象不够结构化，历史上下文可能膨胀；
  - 并发基于线程池，未切换到 `asyncio`；
  - 网页总结与证据管理缺少显式“证据对象/冲突追踪”；
  - 输出格式约束与题型自适应正则未系统化；
  - 缺少面向批评测/抽样评测的一体化 CLI 编排；
  - 日志虽详细，但尚未统一为可机器分析的 JSON 事件流。
- 数据侧确认：
  - 样例在 `data/data_stage_1.jsonl`，题型覆盖中英混合、跨领域多跳、答案多为实体名/年份/数值。

## 3. Proposed Changes

### 3.1 目录与模块重构（在 `round2_deepresearch` 下新建）
- `src/deepresearch/cli.py`
  - 统一 CLI 入口：
    - `--question "..."` 单题模式；
    - `--dataset data/data_stage_1.jsonl --sample-size N --sample-seed S` 抽样评测；
    - `--dataset ... --ids 1,2,3` 指定题目；
    - `--limit` / `--timeout-seconds` 等运行参数。
  - 输出：
    - 单题：终端答案 + trace 日志路径；
    - 批量：预测文件、指标汇总文件（json/csv）。

- `src/deepresearch/orchestrator/react_orchestrator.py`
  - 主 Agent 编排器（ReAct 主循环）。
  - 决策动作集合：`PLAN | SEARCH | READ_SUMMARIZE | ANSWER | FORCE_ANSWER`。
  - 统一回合推进逻辑、预算检查、异常 observe 注入、提前跳出机制。

- `src/deepresearch/agents/planner_agent.py`
  - ReAct 主 Agent 的“规划子模块”：
    - 输入：问题、压缩历史、事实状态、错误/冲突状态、剩余预算。
    - 输出（严格 JSON）：下一步动作、next_question、search_queries、是否可答。
  - 对解析失败/非法字段输出标准化错误对象（用于下一轮 observe）。

- `src/deepresearch/agents/web_summarizer_agent.py`
  - 网页总结 Agent（两段式混合）：
    - Stage A：逐页轻摘要（高召回、低成本）；
    - Stage B：跨页聚合裁剪（高精度，输出证据化事实）。
  - 输出结构：事实条目 + 证据引用 + 置信分 + 冲突标记。

- `src/deepresearch/agents/force_answer_agent.py`
  - 强制回答 Agent：
    - 在时间阈值触发或达到最大轮次时执行；
    - 基于“已确认事实 + 候选答案池 + 题型正则约束”输出唯一答案。

- `src/deepresearch/state/schema.py`
  - 定义核心状态数据结构（`dataclass` / `pydantic`）：
    - `GlobalState`（全局）
    - `RoundTrace`（每轮 think/act/observe）
    - `SearchRecord`（query、结果、耗时、命中数）
    - `ReadRecord`（url、抓取状态、token估计、耗时）
    - `EvidenceFact`（fact、support_urls、confidence、status）
    - `ConflictRecord`（冲突事实对、冲突来源、未决状态）
    - `AnswerCandidate`（候选答案、来源事实、分值）
    - `BudgetState`（总预算、阶段预算、剩余预算）

- `src/deepresearch/state/memory.py`
  - 双层记忆实现：
    - Layer-1（机器态全量）：完整结构化状态（不直接喂给 LLM）；
    - Layer-2（LLM 态压缩）：最近 N 轮摘要 + 高价值事实 + 错误反馈摘要 + 未解决缺口。
  - 提供 `build_llm_context()`，保证输入上下文长度稳定可控。

- `src/deepresearch/tools/search_tools.py`
  - 搜索工具统一接口：
    - 主：Tavily；
    - 备：Serper；
    - 失败重试与回退策略标准化；
    - 查询缓存接入。

- `src/deepresearch/tools/read_tools.py`
  - 网页读取工具统一接口：
    - 主：Jina Reader；
    - 备：直连抓取与正文抽取；
    - URL 读取缓存接入。

- `src/deepresearch/cache/cache.py`
  - 缓存分层：
    - Query 级缓存：`query -> search_results`
    - URL 级缓存：`url -> page_content`
    - Summarize 级缓存：`(question_hash, url_hashes) -> fact_set`
  - TTL + 命中统计 + 冷热分离（可先简版）。

- `src/deepresearch/validation/answer_validator.py`
  - 任务自适应答案校验：
    - 识别题型（年份/纯数字/人名/公司名/英文标题等）；
    - 套用对应正则与后处理清洗；
    - 对不合规输出执行自动修复（trim、去前后缀、去装饰符）。

- `src/deepresearch/logging/json_logger.py`
  - 结构化日志：
    - 统一字段：`trace_id, question_id, round, node, action, latency_ms, status, error_code, budget_left_s`；
    - 关键事件可直接用于后续性能与错误分析。

- `src/deepresearch/eval/evaluator.py`
  - 评测器：
    - 单题/批量评测；
    - 可抽样 N 条；
    - 输出 accuracy、平均耗时、P95、超时率、解析失败率。

- `src/deepresearch/config/settings.py`
  - 统一参数中心：预算、并发度、每轮上限、各阶段 timeout、缓存开关、日志级别、回退开关。

### 3.2 ReAct 主循环（目标行为）
- 每轮输入：
  - 原始问题；
  - 压缩历史上下文（非全量原文）；
  - 已确认事实（高置信）；
  - 冲突事实（待判定）；
  - 本轮预算与全局剩余预算；
  - 上轮错误 observe（如 JSON 解析失败、query 重复、工具超时）。
- 每轮输出动作：
  - `SEARCH`：产生 2-4 个互补查询；
  - `READ_SUMMARIZE`：从候选 URL 中选择若干做阅读+总结；
  - `ANSWER`：已有证据闭环，直接回答并校验；
  - `FORCE_ANSWER`：预算临界触发。
- 预算控制：
  - 全局 600 秒硬上限；
  - 预留最终回答窗口（例如 40~60 秒）；
  - 每阶段软上限（搜索/阅读/总结）+ 超时自动降级；
  - 达到阈值立即跳转 `FORCE_ANSWER`。

### 3.3 两段式网页总结（决策落地）
- Stage A（逐页轻摘要）：
  - 每页独立提取少量“候选事实片段”；
  - 目标：高召回、低 token 消耗、便于并发。
- Stage B（跨页聚合）：
  - 汇总 Stage A 输出，做去重、冲突合并、证据打分；
  - 形成结构化 `EvidenceFact[]`，写入全局状态。
- 这样兼顾：
  - 每页单独处理的鲁棒性；
  - 跨页整合的精准性；
  - 时间可控（可在预算紧张时只执行 Stage A）。

### 3.4 异常与鲁棒性策略
- 规划输出解析失败：写入 `observe.error=PLAN_PARSE_ERROR`，下一轮强制要求 planner 换轨。
- query 重复或无新信息：写入 `observe.error=QUERY_STALE`，提示“切换锚点维度”（时间、地点、人物关系、机构关系）。
- 工具失败：
  - 搜索失败：主工具失败后自动回退备用；
  - 网页失败：Jina 失败后直连；仍失败则记录并跳过。
- 输出非法：
  - 先正则/规则修复；
  - 修复失败再触发一次轻量重写（只改格式不改语义）。

### 3.5 并发与性能（asyncio）
- 使用 `asyncio` 统一编排：
  - 搜索任务并发；
  - URL 读取并发；
  - 逐页轻摘要并发（限流）。
- 关键机制：
  - `Semaphore` 控制外部 API 并发上限；
  - `wait_for` + 分阶段 timeout；
  - 慢任务熔断与提前取消；
  - 预算驱动调度（剩余时间越少，并发策略越保守、步骤越短）。

### 3.6 提示词可扩展性
- 每个节点独立 prompt 模板文件（如 `prompts/planner.md`、`prompts/web_summarizer_stage_a.md`、`prompts/force_answer.md`）。
- 编排器只依赖“输入/输出 schema”，不依赖 prompt 文本内容。
- 后续优化单点 prompt 时，不改主框架。

## 4. Assumptions & Decisions
- 假设：
  - 现有 API key 与外部服务可用（Tavily/Serper/LLM/Jina）。
  - 样例答案以精简实体/数字为主，适合单行输出约束。
  - 首版不引入数据库，缓存先落地本地文件或轻量 KV。
- 决策：
  - 首版仅 CLI，不做 HTTP 服务；
  - 首版 3-Agent，不新增证据裁判 Agent（冲突消解先由总结阶段规则+LLM处理）；
  - 必须输出单一答案，禁止 UNKNOWN；
  - 评测支持：手动单题 + 可配置抽样/多题批跑；
  - 准确率优先，但严格受 10 分钟上限约束。

## 5. Verification Steps
- 功能验证：
  - 单题模式：输入 1 个复杂问题，检查是否在 10 分钟内输出单一答案；
  - 批量模式：指定 `sample-size`（如 10/50/100）运行，输出预测与指标文件；
  - 指定 id 模式：验证可复现性与定向调试能力。
- 质量验证：
  - 统计 accuracy、超时率、空结果率、格式不合法率；
  - 检查“query 重复率”和“无增益轮次比例”是否下降。
- 性能验证：
  - 记录阶段耗时分解（plan/search/read/summarize/answer）；
  - 观察 P95 是否受控在预算内。
- 鲁棒性验证：
  - 人工注入 planner 非法 JSON，确认系统能进入下一轮并自愈；
  - 人工注入工具超时，确认回退链路可用；
  - 人工构造冲突证据，确认最终仍输出单一答案。

## 6. Implementation Sequence
- Step 1：完成目录重构与 schema 定义（state + agent I/O 契约）。
- Step 2：实现 `asyncio` 编排器与预算控制主循环。
- Step 3：迁移并封装搜索/阅读工具，接入多级回退与缓存。
- Step 4：实现两段式网页总结 Agent（逐页轻摘要 + 跨页聚合）。
- Step 5：实现任务自适应答案校验与强制回答 Agent。
- Step 6：接入结构化 JSON 日志与评测器（单题/批量/抽样）。
- Step 7：在 `data/data_stage_1.jsonl` 上进行抽样验证与参数调优。

