# 拼团交易全链路故障诊断 Agent 实现流程

> 本文记录保留下来的 V1 确定性诊断实现。默认主链已经改为由 Qwen3 负责规划查询和最终
> 诊断；V1 只用于显式 `legacy` 回滚和 `shadow` 对照。模型驱动实现见
> [Qwen3 模型驱动运维 Agent 执行步骤](./Qwen3模型驱动运维Agent执行步骤.md)。

## 1. 第一版定位

`s-pay-agent` 是部署在商城和拼团系统旁边的只读诊断服务，不替代任何 Java
微服务，也不参与交易事务。

第一版只解决一个问题：运营人员提供 `orderId`、`outTradeNo`、`teamId` 或
`userId` 后，Agent 回答这笔订单走到哪一步、卡在哪里、证据是什么、下一步应该
人工检查什么。

```text
自然语言或结构化订单标识
  -> 标识解析与数据库交叉验证
  -> 固定的只读工具采集证据
  -> 确定性状态机产生 DiagnosisResult
  -> 中文模板或可选大模型生成大白话说明
```

职责必须分开：

- 工具负责查询事实，不负责猜原因。
- 状态机负责下结论，同一份证据必须得到同一个诊断码。
- 大模型只负责补充理解自然语言和润色说明，不能修改诊断码、证据或建议。

第一版不提供退款、关单、重试通知、发送 MQ、修改 DCC、修改数据库等写操作。

## 2. 项目真实交易链路

```text
商城创建 pay_order
  -> 调拼团服务锁单
  -> group_buy_order_list 记录个人拼团子单
  -> group_buy_order 记录队伍和人数
  -> 支付宝支付回调把 pay_order 推进为 PAY_SUCCESS
  -> 商城同步调用拼团结算
  -> 子单完成、队伍 complete_count + 1
  -> 人数满足后队伍完成并写 notify_task
  -> MQ/HTTP 通知商城
  -> 商城消费成团消息，把 pay_order 推进为 MARKET
  -> 后续业务完成后才可能进入 DEAL_DONE
```

退款链路：

```text
商城或拼团超时发起退单
  -> 拼团子单变为退款状态
  -> 写退款类 notify_task
  -> topic.team_refund
  -> 商城消费者调用支付宝退款
  -> 成功后 pay_order 进入 CLOSE
```

### 2.1 关联键

当前商城创建拼团订单时，把 `pay_order.order_id` 作为外部交易号传给拼团服务：

```text
pay_order.order_id
  = group_buy_order_list.out_trade_no
  -> group_buy_order_list.team_id
  -> group_buy_order.team_id
  -> notify_task.team_id
```

`group_buy_order_list.order_id` 是拼团服务自己的内部订单号，不能和商城
`pay_order.order_id` 混为一谈。诊断器会同时支持两种订单号，并用数据库结果确认。

只输入 `userId` 可能查到多笔订单。Agent 返回最近 10 笔候选订单，不擅自选择其中
一笔。

### 2.2 状态含义

`pay_order.status`：

| 状态 | 含义 |
|---|---|
| `CREATE` | 商城订单已创建，支付信息还未准备完成 |
| `PAY_WAIT` | 等待用户支付或支付回调 |
| `PAY_SUCCESS` | 商城已确认支付成功，拼团/成团通知可能仍在进行 |
| `MARKET` | 商城已经消费成团通知并完成营销结算 |
| `DEAL_DONE` | 后续交易处理完成 |
| `WAIT_REFUND` | 已接受退款，等待退款链继续推进 |
| `CLOSE` | 未支付关单或退款完成 |

`group_buy_order_list.status`：`0初始锁定、1支付结算完成、2退单`。

`group_buy_order.status`：`0拼单中、1完成、2失败、3完成后含退单`。

`notify_task.notify_status`：`0初始、1通知发送成功、2等待重试、3重试失败`。

注意：`notify_status=1` 只能证明拼团服务调用 MQ/HTTP 通知时返回成功，不能单独证明
商城消费者已经完成业务处理。商城订单是否进入 `MARKET` 或 `CLOSE` 才是下游处理
结果的主要旁证。

## 3. 第一版只读工具

所有 SQL 都固定写在工具代码中并使用参数绑定，不存在“让模型生成 SQL”的入口。

```text
query_pay_order(order_id)
query_pay_orders_by_user(user_id, limit=10)
query_group_buy_order_list(out_trade_no | internal_order_id | team_id)
query_group_buy_order(team_id)
query_notify_tasks(team_id)
query_queue_health(queue_name)
query_service_health(service_name)
```

数据源：

- 商城 MySQL：只查 `pay_order`。
- 拼团 MySQL：只查 `group_buy_order_list`、`group_buy_order`、`notify_task`。
- RabbitMQ Management API：只查白名单队列的状态、消费者数量和消息积压。
- Java 健康地址：只查配置白名单中的商城、拼团服务。

每个工具都有独立超时。某个数据源不可用时，诊断继续执行，并把缺失项写入
`missing_evidence`，不能因为缺数据而让大模型补猜。

RabbitMQ 管理接口只能看到队列当前状态，不能回答“某一条已经消费的历史消息是否
到达”。要获得这种工业级证据，后续需要 Java 系统增加带 `messageId/orderId/teamId`
的生产者 Outbox 审计和消费者 Inbox 审计；第一版不改 Java，因此明确保留这个边界。

当前项目也没有支付宝退款流水表，所以 `notify_task` 已成功但商城长期停在
`WAIT_REFUND/PAY_SUCCESS` 时，只能判断为“下游消费或支付宝退款阶段异常”，不能
虚构具体支付宝错误码。

## 4. 标识解析流程

`POST /diagnose` 可以直接传结构化字段，也可以只传一句自然语言。

解析优先级：

1. 使用请求中显式提供的 `order_id/out_trade_no/team_id/user_id`。
2. 从带有 `orderId/outTradeNo/teamId/userId` 标签的文本中确定性提取。
3. 对“订单 202607100001”这类无标签内容提取候选值，并在固定查询范围内验证。
4. 前三步无法解析且配置了模型时，让模型输出严格的标识 JSON，再做格式和数据库验证。

同时提供多个标识时，它们必须指向同一笔业务。解析到不同订单或队伍时返回
`IDENTITY_CONFLICT`，不继续拼接不相关数据。

标识只允许字母、数字、下划线、冒号和短横线，长度不超过 128；自然语言长度不超过
2000，防止超长输入和 SQL 注入尝试。

## 5. 确定性诊断规则

诊断规则按“数据一致性、退款、通知、拼团、支付、正常完成”的优先级执行，严重的不一致
不会被后面的正常状态覆盖。

### 5.1 数据一致性

重点核对：

```text
0 <= complete_count <= lock_count <= target_count
状态为 0/1 的有效子单数量是否等于 lock_count
状态为 1 的子单数量是否等于 complete_count
队伍完成时是否存在 trade_settlement 通知任务
退款任务 parameter_json 是否包含目标订单
```

不一致时返回 `GROUP_COUNT_INCONSISTENT`、`GROUP_COMPLETION_STUCK` 或
`NOTIFY_TASK_MISSING`，并列出实际字段值。

### 5.2 支付链

- `CREATE`：订单支付信息尚未准备好；长期不变时提示检查创建支付单流程。
- `PAY_WAIT` 且未超过 30 分钟：正常等待支付。
- `PAY_WAIT` 超过 30 分钟：`PAYMENT_CALLBACK_STUCK`，提示检查支付宝回调、主动查单和超时关单任务。
- `PAY_SUCCESS` 但拼团子单仍为 `0`，超过 2 分钟：`MARKET_SETTLEMENT_STUCK`。
- `market_type != 1`：`NON_GROUP_BUY_ORDER`，不继续套用拼团规则。

### 5.3 拼团链

- 子单完成、主单未满且未过期：`GROUP_WAITING_MEMBERS`，这是正常等待，不算故障。
- `complete_count >= target_count` 但主单仍为 `0`：`GROUP_COMPLETION_STUCK`。
- 主单未完成但已超过 `valid_end_time`：`GROUP_EXPIRED`，继续检查退款任务。
- 主单为 `1`：进入通知链检查。

### 5.4 通知链

- 主单完成但没有 `trade_settlement` 任务：`NOTIFY_TASK_MISSING`。
- 通知状态 `0` 且未超过阈值：`NOTIFY_PENDING`。
- 通知状态 `0` 超过 30 分钟：`NOTIFY_PENDING_STUCK`。
- 通知状态 `2`：`NOTIFY_RETRYING`。
- 通知状态 `3`：`NOTIFY_FAILED`。
- 通知状态 `1`，商城订单仍未进入 `MARKET`：超过阈值后返回 `DOWNSTREAM_CONSUME_STUCK`。
- 商城订单进入 `MARKET/DEAL_DONE`：`ORDER_COMPLETED`。

### 5.5 退款链

- 子单已退或商城进入 `WAIT_REFUND`，但没有匹配的退款通知任务：`REFUND_NOTIFY_MISSING`。
- 退款任务状态 `0/2/3`：分别返回等待、重试、失败诊断码。
- 退款任务状态 `1`，商城超过阈值仍为 `WAIT_REFUND/PAY_SUCCESS`：`REFUND_DOWNSTREAM_STUCK`。
- 商城订单为 `CLOSE` 且存在退款证据：`REFUND_COMPLETED`。

阈值通过环境变量配置，默认支付等待 30 分钟、支付后拼团结算 2 分钟、通知 30 分钟。

## 6. API 契约

### 6.1 结构化诊断

```http
POST /diagnose
Authorization: Bearer <secret>
X-Operator-Id: operator-001
Content-Type: application/json
```

```json
{
  "message": "订单 202607100001 付款后为什么没成团？",
  "order_id": null,
  "out_trade_no": null,
  "team_id": null,
  "user_id": null
}
```

返回 `DiagnosisResult`：

```json
{
  "request_id": "...",
  "diagnosed_at": "...",
  "outcome": "DIAGNOSED",
  "resolved_identity": {},
  "current_stage": "NOTIFICATION",
  "diagnosis_code": "NOTIFY_RETRYING",
  "conclusion": "成团通知正在重试",
  "direct_cause": "拼团已经完成，但通知任务最近一次执行失败。",
  "evidence": [],
  "recommendations": [],
  "confidence": "HIGH",
  "missing_evidence": [],
  "candidate_orders": [],
  "rendered_message": "..."
}
```

### 6.2 兼容接口

原有 `POST /invoke` 和 `POST /{agent_id}/invoke` 保留 `type/content` 响应，内部调用
同一个诊断服务，把 `rendered_message` 作为 `content` 返回。

`GET /health` 只表示 Agent 进程存活；`GET /ready` 返回已配置数据源的可用情况。依赖
部分失败不会让进程退出，但会使 readiness 状态变为 `degraded`。

## 7. 大模型边界

模型使用可选的 OpenAI 兼容 `/chat/completions` 接口，不依赖 LangChain。

- 未配置模型时，全部功能仍能运行。
- 模型解析结果必须通过 Pydantic 校验和数据库交叉验证。
- 状态机运行完成后，模型只能根据脱敏后的 `DiagnosisResult` 生成说明文字。
- 模型返回非法内容、超时或服务不可用时，自动回退固定中文模板。
- 模型不能调用数据工具，也无法执行 SQL、HTTP 业务接口或 MQ 操作。

## 8. 配置与安全

配置全部使用 `S_PAY_AGENT_` 环境变量，主要包括：

```text
ENVIRONMENT
AUTH_SECRET
MALL_MYSQL_HOST/PORT/USER/PASSWORD/DATABASE
MARKET_MYSQL_HOST/PORT/USER/PASSWORD/DATABASE
RABBITMQ_MANAGEMENT_URL/USER/PASSWORD/VHOST
GROUP_BUY_HEALTH_URL
MALL_HEALTH_URL
LLM_ENABLED/LLM_BASE_URL/LLM_API_KEY/LLM_MODEL
TOOL_TIMEOUT_SECONDS
PAYMENT_STUCK_SECONDS
SETTLEMENT_STUCK_SECONDS
NOTIFY_STUCK_SECONDS
```

生产环境要求：

- `AUTH_SECRET` 不得为空，否则服务拒绝启动。
- `/diagnose`、`/invoke`、`/info`、`/ready` 必须通过 Bearer 鉴权。
- 诊断请求携带 `X-Operator-Id`，日志只记录操作员、`request_id`、诊断码和耗时。
- MySQL 账号必须只授予目标表的 `SELECT` 权限。
- 队列和服务只能查询配置白名单中的名称。

开发环境允许暂不配置外部依赖。此时接口返回 `PARTIAL/NOT_CONFIGURED`，用于先运行
单元测试和查看 API，不会返回伪造业务数据。

## 9. 测试与验收

单元测试使用假工具和 HTTP Mock，不依赖真实数据库：

- 支付等待和支付回调超时。
- 支付成功但拼团结算没有推进。
- 正常等待成团和主子单计数不一致。
- 成团通知缺失、等待、重试、失败和下游未消费。
- 退款通知缺失、重试、失败和支付宝阶段疑似卡住。
- `MARKET/CLOSE` 等正常完成状态。
- `userId` 多订单候选、标识冲突、订单不存在、非拼团订单。
- 数据库、RabbitMQ、健康接口分别超时后的部分诊断。
- 非法标识、队列白名单、鉴权和模型回退。

验收标准：

1. 同一份证据重复诊断，`diagnosis_code/evidence/recommendations` 完全一致。
2. 任一外部依赖故障不会触发模型编造证据，也不会让整个请求无条件返回 500。
3. SQL 全部为固定参数化 `SELECT`，项目中不存在写库、退款、关单、发 MQ 或 DCC 修改能力。
4. 所有测试通过，且修改范围只在 `s-pay-agent`。

## 10. 第二阶段运维工作台

Agent 在 `http://127.0.0.1:8808/` 提供只读诊断工作台。页面仍然调用第一版的
`POST /diagnose`，不会绕过状态机，也没有新增任何写操作。

工作台支持自然语言和四类业务标识输入，展示依赖健康、当前阶段、确定性诊断码、
关联身份、证据快照、人工建议和缺失证据。只输入 `userId` 时，候选订单由接口返回，
运营人员选择后再使用 `orderId` 发起第二次诊断。

商城 Vue 只增加 `/ops` 容器路由，通过 iframe 加载 Agent 的 `/?embed=1` 页面。
Agent 页面与 API 保持同源，因此不开放 CORS；商城也不接触 Bearer Token。允许嵌入的
商城来源由 `S_PAY_AGENT_UI_FRAME_ANCESTORS` 白名单控制。生产环境还必须由网关限制
运维入口，并同时使用 HTTPS。

页面本身允许公开加载，业务数据接口继续执行原有 Bearer 鉴权。操作员编号保存在
浏览器会话中，Token 只保存在当前页面内存，不进入 URL、日志或持久化存储。

## 11. 后续工业化演进

第一版稳定运行后，再按顺序增加：

1. Java 生产者 Outbox 和消费者 Inbox 审计，补齐单消息级证据。
2. 支付宝退款请求/响应审计，精确定位退款错误码。
3. Prometheus 指标、集中日志、TraceId 串联和诊断效果评测集。
4. 影子运行和人工复核，统计诊断准确率与误报率。
5. 最后才考虑带审批、幂等保护和完整审计的单任务通知重试。

自动退款、自动关单、自动改配置和任意 MQ 发送不在当前规划内。
