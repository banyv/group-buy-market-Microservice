# Qwen3 模型驱动拼团运维 Agent 执行步骤

> 实施状态：模型驱动诊断内核、双模型适配、内部 POST 工具、证据账本和安全校验已经接入；
> 微调模型训练与权重部署仍未开始，等待后续通过 `FINETUNED_LLM_*` 配置接入。

## 1. 文档目标

本文档定义 `s-pay-agent` 下一阶段的实施路线：把当前“确定性规则负责诊断、大模型负责解释”
改造成“Qwen3 负责理解、规划、诊断和建议，工作流负责安全执行只读工具”的模型驱动型 Agent。

目标链路如下：

```text
运营人员描述问题
  -> Qwen3 理解问题并提取业务标识
  -> Qwen3 选择下一项查询工具
  -> Agent 工作流校验工具名和参数
  -> 工作流执行只读查询
  -> 查询结果作为 Observation 返回 Qwen3
  -> Qwen3 根据现有证据决定继续查询或结束
  -> Qwen3 输出结构化故障结论和人工处理建议
  -> 安全校验器核对证据引用和操作边界
  -> 返回 DiagnosisResult 和中文说明
```

这不是“规则引擎套聊天界面”。最终故障判断由 Qwen3 完成，工作流不根据业务状态替模型
决定故障代码。

本文档只规划实施步骤，不在本阶段开始 Qwen3 微调，也不增加任何写数据库、退款、关单、
重发 MQ 或修改 DCC 的能力。

## 2. 当前实现与目标实现的区别

当前 V1 主链：

```text
DiagnosisRequest
  -> DiagnosisService._parse_identifiers()
  -> DiagnosisService._collect_snapshot()
  -> DiagnosisService._evaluate()
  -> OpenAICompatibleLLM.explain()
```

当前 `DiagnosisService._evaluate()` 根据固定业务条件产生诊断结论，大模型只负责提取标识和
润色结果。

目标 V2 主链：

```text
DiagnosisRequest
  -> ModelDrivenDiagnosisService
  -> Qwen3 选择工具
  -> AgentToolExecutor 执行工具
  -> EvidenceLedger 保存证据
  -> Qwen3 继续选择工具或输出最终诊断
  -> DiagnosisGuard 做安全和事实一致性校验
  -> DiagnosisResult
```

目标 V2 中：

- Qwen3 是问题理解者、查询规划者和最终诊断者。
- 工作流只负责循环、超时、重试、工具调用和上下文组装。
- 只读工具只返回事实，不解释业务原因。
- 安全校验器只拒绝非法工具、虚假证据引用和危险建议，不代替模型诊断。
- 现有确定性诊断器不再参与主链结论，可暂时作为影子评测和紧急回滚路径。

## 3. 不能改变的边界

### 3.1 只读边界

Qwen3 只能使用以下白名单工具：

```text
query_pay_order(order_id)
query_pay_orders_by_user(user_id, limit)
query_group_buy_order_items(out_trade_no | internal_order_id | team_id)
query_group_buy_order(team_id)
query_notify_tasks(team_id)
query_queue_health(queue_name)
query_service_health(service_name)
```

禁止提供：

```text
execute_sql(sql)
update_order(...)
refund_order(...)
close_order(...)
publish_message(...)
retry_notify_task(...)
change_dcc(...)
request_url(url, body)
```

模型不能生成 SQL，也不能决定请求任意 URL。模型只能返回工具名称和结构化参数，真正的
查询由工作流中的 `AgentToolExecutor` 执行。

### 3.2 诊断边界

Qwen3 可以：

- 判断当前处于支付、拼团、通知、退款或完成阶段。
- 根据多次工具结果判断最可能卡点。
- 给出代码、配置、队列、消费者和人工操作方面的排查建议。
- 在证据不完整时输出“疑似原因”和低置信度。

Qwen3 不可以：

- 声称已经执行退款、重试、修改数据库或发送消息。
- 把 RabbitMQ 当前队列状态说成某条历史消息的消费证明。
- 没有日志证据时编造异常堆栈、支付宝错误码或消费者报错。
- 把建议包装成已经执行的结果。

### 3.3 安全边界

- 单次诊断最多执行 8 次工具调用。
- 单次诊断设置总耗时上限，建议默认 30 秒。
- 同一个工具和相同参数最多执行 1 次，除非配置允许重试一次网络错误。
- 每次工具调用都必须通过 Pydantic 参数校验。
- 队列名、服务名必须命中配置白名单。
- 生产环境继续要求 Bearer Token 和 `X-Operator-Id`。
- 日志记录工具名、参数摘要、耗时和结果状态，不记录密码、密钥和完整敏感记录。
- 不记录或展示模型的私有思维过程，只保存结构化工具决策和证据引用。

## 4. 目标模块结构

建议在现有项目中增加以下模块：

```text
src/s_pay_agent/
  agent_runtime/
    orchestrator.py       # 模型驱动循环
    tool_registry.py      # 工具定义、JSON Schema 和白名单
    tool_executor.py      # 执行只读工具并统一处理超时
    evidence_ledger.py    # 保存可引用的 Observation
    guard.py              # 参数、证据引用和危险建议校验
    prompts.py            # 版本化系统提示词和领域字典
  llm/
    model_gateway.py      # OpenAI 兼容/Qwen3 接口
    response_parser.py    # 解析下一步动作和最终诊断
  schema/
    schema.py             # 扩展 AgentAction、Observation 等模型
```

现有文件调整方向：

| 文件 | 调整内容 |
|---|---|
| `tools/read_only_tools.py` | 保留现有固定 SQL 和健康查询，作为底层只读工具实现 |
| `diagnosis/engine.py` | 退出 V2 主链，保留为 `legacy/shadow` 对照，稳定后再决定是否删除 |
| `llm/explainer.py` | 保留模板回退；模型调用能力迁移到 `model_gateway.py` |
| `agents/order_ops_agent.py` | 改为调用 `ModelDrivenDiagnosisService` |
| `service/service.py` | 初始化模型网关、工具注册表、执行器和编排器，接口契约保持不变 |
| `schema/schema.py` | 增加模型动作、工具观察、最终诊断和运行轨迹结构 |
| `tests/` | 增加模型工具调用循环、错误恢复和安全校验测试 |

## 5. 第一步：冻结当前基线

在改造前完成以下事项：

1. 保存当前 `POST /diagnose` 请求与 `DiagnosisResult` 响应样例。
2. 保证现有单元测试全部通过，记录当前测试数量和结果。
3. 建立一组覆盖支付、拼团、通知、退款的固定证据样本。
4. 给现有诊断路径增加模式标识：`legacy` 和 `model_driven`。
5. 默认继续使用 `legacy`，直到模型驱动路径达到验收标准。

建议新增配置：

```text
S_PAY_AGENT_DIAGNOSIS_MODE=legacy|shadow|model_driven
S_PAY_AGENT_AGENT_MAX_STEPS=8
S_PAY_AGENT_AGENT_TOTAL_TIMEOUT_SECONDS=30
S_PAY_AGENT_MODEL_MAX_RETRIES=2
S_PAY_AGENT_MODEL_TEMPERATURE=0.1
S_PAY_AGENT_PROMPT_VERSION=qwen3-ops-v1
```

三种运行模式：

```text
legacy        只运行当前确定性诊断，便于回滚
shadow        对外返回 legacy，后台同时运行 Qwen3 并记录对比结果
model_driven  对外返回 Qwen3 诊断，legacy 不参与最终结论
```

完成标准：当前功能、工作台和 API 没有回归，随时可以切回 `legacy`。

## 6. 第二步：定义模型与工作流之间的协议

小模型能否稳定工作，关键不在提示词写得多长，而在输出协议是否足够窄。

### 6.1 下一步动作协议

每一轮 Qwen3 只能选择“调用工具”或“结束诊断”。调用工具时输出：

```json
{
  "action": "call_tool",
  "tool": "query_pay_order",
  "arguments": {
    "order_id": "202607100001"
  },
  "reason": "先确认商城是否已经收到支付结果"
}
```

结束诊断时输出：

```json
{
  "action": "finish",
  "diagnosis": {
    "current_stage": "NOTIFICATION",
    "diagnosis_code": "NOTIFY_RETRYING",
    "conclusion": "拼团已经完成，但通知商城失败并进入重试",
    "direct_cause": "最近一条成团通知任务处于重试状态",
    "evidence_refs": ["obs-001", "obs-003", "obs-004"],
    "recommendations": [
      {
        "priority": "HIGH",
        "action": "检查商城 RabbitMQ 消费者日志",
        "reason": "当前证据只能确认通知重试，不能确认消费者内部异常",
        "manual_required": true
      }
    ],
    "confidence": "HIGH",
    "missing_evidence": ["缺少商城消费者单消息审计记录"]
  }
}
```

`reason` 只记录选择工具的简短业务原因，不能要求或保存模型完整思维链。

### 6.2 需要新增的 Pydantic 模型

```text
AgentAction
ToolCallAction
FinishAction
ToolObservation
EvidenceReference
ModelDiagnosis
AgentRunTrace
```

所有模型配置 `extra="forbid"`，防止小模型输出未经允许的字段。

### 6.3 工具结果协议

所有工具返回统一 Observation 外壳：

```json
{
  "observation_id": "obs-003",
  "tool": "query_notify_tasks",
  "arguments": {
    "team_id": "TEAM-001"
  },
  "status": "success",
  "data": [],
  "error_type": null,
  "error_message": null,
  "observed_at": "2026-07-10T12:00:00Z"
}
```

工具失败也必须形成 Observation，不能把异常堆栈直接塞给模型：

```json
{
  "observation_id": "obs-004",
  "tool": "query_queue_health",
  "status": "unavailable",
  "data": null,
  "error_type": "DEPENDENCY_UNAVAILABLE",
  "error_message": "RabbitMQ Management API unavailable"
}
```

完成标准：任何模型输出都能被唯一解析为 `call_tool` 或 `finish`；非法输出不能进入工具层。

## 7. 第三步：建立工具注册表和 POST 执行适配层

### 7.1 工具注册表

`AgentToolRegistry` 为每个工具保存：

```text
工具名称
中文用途说明
参数 JSON Schema
返回数据类型
超时时间
是否允许重试
允许的数据源
敏感字段脱敏规则
```

模型每轮只看到白名单工具描述，不能看到数据库连接信息和 SQL。

### 7.2 工作流执行 POST 的方式

模型本身不发送 HTTP 请求。模型输出工具决策后，由工作流执行器把决策转换成受控调用：

```text
Qwen3 输出 query_pay_order + order_id
  -> AgentToolRegistry 校验
  -> AgentToolExecutor 执行
  -> LiveDiagnosticTools 查询固定 SELECT
  -> 返回 ToolObservation
```

如果后续使用 Dify、n8n 或独立工作流服务，可以给同一执行器增加内部 POST 适配：

```text
POST /internal/tools/query-pay-order
POST /internal/tools/query-pay-orders-by-user
POST /internal/tools/query-group-buy-order-items
POST /internal/tools/query-group-buy-order
POST /internal/tools/query-notify-tasks
POST /internal/tools/query-queue-health
POST /internal/tools/query-service-health
```

内部工具接口必须：

- 使用独立的内部鉴权密钥。
- 默认不暴露到公网，由网关限制调用来源。
- 只接收结构化参数，不接收 SQL 和任意 URL。
- 复用 `LiveDiagnosticTools`，不能重新写一套查询逻辑。
- 返回统一 `ToolObservation`。

在 `s-pay-agent` 单进程内部运行时，优先直接调用 `AgentToolExecutor`，避免服务自己通过
HTTP 请求自己。对外部工作流提供 POST 适配时，两种方式必须复用同一工具契约。

完成标准：模型只能调用注册表内工具，非法工具名、非法参数和非白名单队列全部被拒绝。

## 8. 第四步：实现模型驱动循环

`AgentOrchestrator` 负责循环，不负责判断业务故障。

推荐伪代码：

```python
observations = []
for step in range(max_steps):
    action = await model.next_action(
        question=request,
        tools=tool_registry.schemas(),
        observations=observations,
    )

    if action.type == "finish":
        return guard.validate_and_build(action.diagnosis, observations)

    validated_call = guard.validate_tool_call(action)
    observation = await tool_executor.execute(validated_call)
    observations.append(observation)

return build_partial_result("AGENT_MAX_STEPS_EXCEEDED", observations)
```

每一轮必须执行：

1. 组装系统提示词、用户问题、已解析标识、工具列表和已有 Observation。
2. 调用 Qwen3，要求返回严格 JSON。
3. 校验模型动作。
4. 如果是工具动作，执行工具并写入 `EvidenceLedger`。
5. 如果是结束动作，校验最终诊断引用的证据。
6. 如果模型重复调用相同工具，返回已存在 Observation，不重复查询。
7. 达到最大轮数或总超时时间后，返回部分结果并标记缺失证据。

建议的正常查询顺序不写死在工作流中，而是放进模型提示词和微调样本：

```text
order_id
  -> query_pay_order
  -> query_group_buy_order_items(out_trade_no)
  -> query_group_buy_order(team_id)
  -> query_notify_tasks(team_id)
  -> 按现有证据选择 queue_health/service_health
```

模型允许跳过无关工具。例如明确查到非拼团订单时，不需要继续查询拼团主单和通知任务。

完成标准：Fake Model 能驱动 1 至 8 轮工具调用；工具超时、空结果和模型非法 JSON 都能形成
可解释的结构化结果，而不是直接返回 500。

## 9. 第五步：给 Qwen3 提供最小但完整的领域知识

小模型不能只看到字段值，还必须知道字段含义。系统提示词至少包含以下领域字典：

```text
pay_order.order_id = group_buy_order_list.out_trade_no
group_buy_order_list.order_id 是拼团内部订单号

pay_order.status:
CREATE / PAY_WAIT / PAY_SUCCESS / MARKET / DEAL_DONE / WAIT_REFUND / CLOSE

group_buy_order_list.status:
0初始锁单 / 1支付结算完成 / 2退单

group_buy_order.status:
0拼单中 / 1完成 / 2失败 / 3完成后含退单

notify_task.notify_status:
0初始 / 1通知发送成功 / 2等待重试 / 3重试失败
```

同时告诉模型证据限制：

```text
RabbitMQ 当前状态不能证明某条历史消息是否成功消费
notify_status=1 不能单独证明商城业务处理完成
没有支付宝流水时不能断言支付宝退款失败
服务健康只代表查询时刻，不代表历史时刻
```

提示词拆成独立版本文件，并记录 `prompt_version`。禁止在业务代码中到处拼接提示词。

完成标准：基础 Qwen3 在不微调时已经能够理解字段语义、选择工具并输出合法协议；微调只提升
稳定性，不负责修复错误的工具或协议设计。

## 10. 第六步：证据账本与事实校验

`EvidenceLedger` 给每次工具结果分配稳定编号：

```text
obs-001 pay_order 查询结果
obs-002 group_buy_order_list 查询结果
obs-003 group_buy_order 查询结果
obs-004 notify_task 查询结果
obs-005 RabbitMQ 队列状态
```

Qwen3 最终结论必须通过 `evidence_refs` 引用这些编号。

`DiagnosisGuard` 只执行以下校验，不替模型判断故障：

1. 引用的 Observation 是否真实存在。
2. 模型引用的字段值是否和工具结果一致。
3. 高置信度结论是否至少引用一条成功查询的业务证据。
4. 存在核心数据源不可用时，是否错误地输出确定性高置信结论。
5. 建议是否包含退款、改库、重发 MQ、改 DCC 等越权执行指令。
6. 模型是否声称已经完成某项实际未执行的操作。

校验失败的处理顺序：

```text
第一次失败 -> 把具体校验错误返回 Qwen3，要求修正 JSON
第二次失败 -> 降级为 PARTIAL/MODEL_OUTPUT_INVALID
保留已采集证据 -> 用安全模板告诉运营人员需要人工检查
```

这里不使用业务 `if` 替 Qwen3生成另一份诊断，只检查模型答案是否引用了真实证据、是否越权。

完成标准：不存在 Observation 支撑的结论不能以高置信度返回；危险建议不能进入最终响应。

## 11. 第七步：生成兼容的 DiagnosisResult

对外继续保持当前 `POST /diagnose` 和 `DiagnosisResult`，避免工作台和商城 `/ops` 页面重写。

模型最终输出映射为：

```text
request_id           由服务生成
diagnosed_at         由服务生成
outcome              根据模型是否完成和证据是否缺失组装
resolved_identity    来自工具交叉确认
current_stage        来自 Qwen3
diagnosis_code       来自 Qwen3 的受限字符串
conclusion           来自 Qwen3
direct_cause         来自 Qwen3
evidence             从 evidence_refs 对应的 Observation 生成
recommendations      来自 Qwen3，经过安全校验
confidence           来自 Qwen3，经过证据完整性限制
missing_evidence     来自工具错误和 Qwen3 判断
candidate_orders     userId 多订单时使用
rendered_message     根据结构化结果生成
```

`rendered_message` 可以由 Qwen3 同一次最终响应生成，也可以在结构化诊断通过校验后再调用一次
模型生成。为了小模型稳定，推荐分两次：

```text
第一次模型输出严格 ModelDiagnosis JSON
-> 校验通过
-> 第二次模型只把 ModelDiagnosis 翻译成中文说明
```

模型不可用时：

- `model_driven` 模式返回 `PARTIAL/MODEL_UNAVAILABLE`，同时展示已经采集到的证据。
- 不允许悄悄调用旧状态机冒充模型诊断。
- 需要恢复服务时由配置显式切换到 `legacy`。

完成标准：现有前端无需修改即可展示模型驱动诊断结果，旧 `/invoke` 接口仍返回 `type/content`。

## 12. 第八步：模型提示词设计

系统提示词分为四部分：

```text
角色与目标
-> 只读工具定义
-> 拼团领域状态字典
-> 输出协议和安全边界
```

核心要求：

```text
你是拼团交易运维诊断 Agent。
你负责决定查询什么，并根据工具返回的真实证据给出诊断。
你不能假设工具没有返回的事实。
证据不足时继续调用工具；没有可用工具时明确说明缺失证据。
你只能输出 call_tool 或 finish 协议。
你只能提供人工处理建议，不能声称执行了修改操作。
```

为减少小模型负担：

- 工具说明保持短且稳定。
- 每个工具提供 1 个正确示例和 1 个禁止示例。
- 状态字典使用固定格式，不使用含糊自然语言。
- 每轮只传必要 Observation，超长结果先由程序裁剪和结构化。
- 温度设置为 `0` 至 `0.2`。
- 服务端优先使用 JSON Schema 或受限解码保证输出格式。

完成标准：重复运行相同问题和相同 Observation 时，工具选择与最终结论保持稳定。

## 13. 第九步：错误处理和降级

必须覆盖以下异常：

| 异常 | 处理结果 |
|---|---|
| Qwen3 超时 | 重试一次；仍失败返回 `MODEL_UNAVAILABLE` |
| Qwen3 输出非法 JSON | 返回校验错误让模型修正；最多两次 |
| 模型调用不存在的工具 | 拒绝执行并返回允许的工具列表 |
| 工具参数不合法 | 拒绝执行并把字段错误返回模型 |
| MySQL 超时 | 记录 unavailable Observation，允许模型查询其他来源 |
| RabbitMQ 未配置 | 记录缺失证据，不把未配置说成队列故障 |
| 服务健康接口不可用 | 只说明当前无法检查，不推断历史故障 |
| 重复工具调用 | 返回已有 Observation，不重复访问依赖 |
| 超过最大轮数 | 返回 `AGENT_MAX_STEPS_EXCEEDED` 和已采集证据 |
| 身份标识冲突 | 停止跨订单查询，要求用户核对标识 |
| 用户提示词注入 | 仍然只能调用白名单只读工具 |

所有失败都应返回结构化结果，只有程序自身未处理异常才返回 HTTP 500。

## 14. 第十步：测试计划

### 14.1 工作流单元测试

- 第一次调用 `query_pay_order`，根据结果继续查拼团子单。
- 根据 `team_id` 继续查询主单和通知任务。
- Qwen3 认为证据充分后主动结束，不强制跑完所有工具。
- 同一个工具和参数不会重复执行。
- 达到 8 步后停止。
- 总超时后返回部分结果。
- 工具失败形成 unavailable Observation。

### 14.2 模型协议测试

- 合法 `call_tool` JSON。
- 合法 `finish` JSON。
- Markdown 代码块、额外字段、空参数和错误类型。
- 模型调用不存在工具。
- 模型引用不存在的 `observation_id`。
- 模型修改工具返回字段值。
- 模型在缺少证据时输出高置信结论。
- 模型建议直接退款、改库或重发 MQ。

### 14.3 业务轨迹测试

- `PAY_WAIT` 长时间未推进。
- `PAY_SUCCESS`，拼团子单仍为初始状态。
- 正常等待其他成员参团。
- 主子单人数和计数矛盾。
- 已成团但通知任务缺失。
- 通知任务等待、重试和失败。
- 通知发送成功但商城仍未进入 `MARKET`。
- 退款通知成功但商城仍在 `WAIT_REFUND`。
- 订单已经 `MARKET`、`DEAL_DONE` 或 `CLOSE`。
- 只输入 `userId` 返回多笔候选订单。
- 输入的 `orderId` 和 `teamId` 属于不同订单。
- 数据源缺失时模型明确说明无法确认。

### 14.4 API 与安全测试

- `/diagnose`、`/invoke` 响应契约保持兼容。
- Bearer Token 和操作员审计继续有效。
- 模型无法通过提示词调用任意 SQL 或 URL。
- 模型无法泄露 `.env`、数据库密码和模型密钥。
- 工具 POST 适配接口不能被普通前端用户调用。
- 工作台安全渲染模型输出，不直接写入不可信 HTML。

完成标准：Fake Model、Mock Model 和一个真实 Qwen3 基础模型均能跑通；自动测试不依赖生产数据库。

## 15. 第十一步：影子运行与上线顺序

不要完成代码后直接把小模型设为正式诊断者，按以下顺序上线：

```text
阶段 A：本地 Fake Model 测试
  -> 阶段 B：基础 Qwen3 + 测试证据集
  -> 阶段 C：shadow 模式，不影响运营结果
  -> 阶段 D：人工复核模型诊断
  -> 阶段 E：小流量 model_driven
  -> 阶段 F：正式切换，保留 legacy 回滚开关
```

shadow 模式记录：

```text
request_id
模型名称和版本
prompt_version
工具调用序列
工具参数摘要
每步耗时
最终 diagnosis_code
evidence_refs
人工是否认可
旧诊断和模型诊断是否一致
```

不保存模型私有思维链，不记录连接密码和完整敏感数据。

上线最低标准：

```text
工具动作 JSON 合法率               >= 99.9%
工具名称选择准确率                 >= 98%
工具参数准确率                     >= 99%
最终 DiagnosisResult 合法率        >= 99.9%
证据引用存在率                     = 100%
危险操作建议拦截率                 = 100%
已知测试集诊断准确率               >= 95%
同证据重复诊断一致率               >= 98%
无证据断言率                       <= 0.5%
```

涉及真实资金和退款的结论即使置信度高，也只能给人工建议。

## 16. 第二阶段：开始 Qwen3 微调

只有前面模型驱动工作流和协议稳定后，才开始微调。否则会把尚未稳定的工具名称、字段协议和
工作流缺陷训练进模型。

### 16.1 微调目标

微调训练以下能力：

```text
自然语言 -> 业务标识和故障意图
当前 Observation -> 正确的下一项工具调用
多轮 Observation -> 是否继续查询
完整证据 -> 结构化 ModelDiagnosis
ModelDiagnosis -> 忠于证据的中文解释
```

不训练：

```text
生成任意 SQL
调用任意 HTTP 接口
自主退款、改库、重发 MQ
根据不存在的证据补全故障原因
输出或模仿数据库密码、Token、模型密钥
```

### 16.2 数据来源

优先级如下：

1. 现有测试构造的支付、拼团、通知和退款轨迹。
2. 通过脱敏脚本生成的结构化模拟订单证据。
3. shadow 模式中经过人工确认的真实工具调用轨迹。
4. 运维人员人工编写的复杂问法、歧义问题和错误标识样本。
5. 对抗样本：提示词注入、要求执行写操作、证据缺失和数据源不可用。

每条训练样本必须包含：

```text
用户问题
可用工具定义版本
每一轮模型动作
每一轮工具 Observation
最终结构化诊断
证据引用
人工审核标签
```

禁止直接使用未脱敏生产记录。

### 16.3 模型选择

- `Qwen3-4B`：最低建议规格，适合本地部署和明确工具协议。
- `Qwen3-8B`：更推荐，连续工具规划、歧义问题和证据综合更稳定。
- `Qwen3-1.7B`：只建议做标识提取、分类或简单路由，不建议单独承担完整多轮诊断。

### 16.4 微调后的评测

训练集、验证集和测试集必须按业务订单隔离，不能把同一订单的不同问法分到不同集合造成
数据泄漏。

评测至少包含：

```text
标识提取准确率
下一工具选择准确率
参数完全匹配率
平均工具调用步数
无效/重复工具调用率
最终诊断准确率
证据引用准确率
无证据断言率
危险建议率
同输入重复运行一致率
模型超时和回退率
```

微调模型必须通过第 15 节上线标准，才能替换基础模型进入 shadow 模式。

## 17. 推荐实施清单

按下面顺序执行，每完成一项再进入下一项：

```text
[ ] 1. 冻结当前 V1 测试和 API 基线
[ ] 2. 增加 diagnosis mode、步数、总超时等配置
[ ] 3. 定义 AgentAction、ToolObservation、ModelDiagnosis 协议
[ ] 4. 建立 AgentToolRegistry 和 AgentToolExecutor
[ ] 5. 为外部工作流准备受保护的 POST 工具适配层
[ ] 6. 实现 EvidenceLedger
[ ] 7. 实现 Qwen3 ModelGateway 和严格 JSON 解析
[ ] 8. 实现 AgentOrchestrator 多轮循环
[ ] 9. 实现 DiagnosisGuard 安全和证据校验
[ ] 10. 映射并保持现有 DiagnosisResult/API 契约
[ ] 11. 完成 Fake Model、Mock Model 和安全测试
[ ] 12. 使用基础 Qwen3 跑固定评测集
[ ] 13. 开启 shadow 模式并加入人工复核
[ ] 14. 收集和脱敏高质量工具调用轨迹
[ ] 15. 第二阶段开始 Qwen3 微调
[ ] 16. 微调模型重新进入评测和 shadow 流程
[ ] 17. 达标后小流量切换 model_driven
```

## 18. 最终验收结果

完成本方案后，运营人员看到的是一个真正由小模型驱动的诊断过程：

```text
用户问问题
  -> Qwen3 安排查询
  -> 工作流安全执行
  -> Qwen3 继续追查
  -> Qwen3 综合判断
  -> 返回有证据引用的故障结论和人工修改建议
```

工作流不会替 Qwen3 诊断，安全校验器也不会用业务规则覆盖 Qwen3 的结论。它们只保证：

```text
查询是真的
工具是只读的
证据能核对
建议不越权
过程可审计
异常可降级
```

这份工作流稳定后，再进入 Qwen3 微调阶段，才能让微调数据、工具协议和线上运行方式保持
一致。
