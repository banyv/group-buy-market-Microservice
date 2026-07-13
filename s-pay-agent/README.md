# S Pay Agent：拼团交易只读诊断服务

`s-pay-agent` 是“高并发拼团交易与智能运维系统”的只读诊断旁车。它位于支付商城、拼团服务之外，不参与下单、支付、退款和发货；它的职责是把运营人员的一句“这个订单怎么了”，变成一条可核对的订单证据链和一段通俗中文结论。

这个模块的核心不是“让大模型自己写 SQL”。当前实现由 GPT/OpenAI 兼容模型下发受控命令，Python 固定工作流执行参数化只读查询，再将真实结果交回模型归因和表达。这样既保留模型的分析能力，也不会让模型接触数据库密码、任意 SQL、MQ 发布权限或业务写操作。

```text
运营输入 order_id
  -> 第一轮 GPT 输出 collect_order_path
  -> 固定订单工作流查询两库、通知、审计、MQ 与服务健康
  -> EvidenceLedger 保存每条真实 Observation
  -> 证据回传第二轮 GPT
  -> GPT 补充白名单查询或 finish 输出中文诊断
  -> Guard 校验事实、规范码和只读边界
  -> DiagnosisResult + 工作台展示
```

Agent 不能退款、关单、重发消息、修改 DCC、写数据库、消费/发布 MQ，也不能执行任意 SQL。它输出的人工建议也只能是人工核对建议，不能伪装成自动修复动作。

## 项目中的位置

```text
group-buy-market-web 的 /ops 页面
  -> iframe 加载 s-pay-agent 内置工作台
  -> POST /diagnose
  -> s-pay-agent :8808
      -> s-pay-mall MySQL（只读 pay_order、消费审计）
      -> group_buy_market MySQL（只读子单、团主单、通知任务）
      -> RabbitMQ Management API（只读队列、消费者、DLQ 快照）
      -> 两个 Java 服务的 /actuator/health
      -> GPT/OpenAI 兼容模型
```

完整交易仍由 Java 微服务承担：拼团服务负责试算、锁单、结算、通知任务；商城负责登录、支付、订单终态和 MQ 消费。Agent 只读取这些真实状态，不改变它们。

## 1. 模型、工作流与 Guard 如何配合

### GPT 负责“下什么诊断命令”，不负责直接查库

当前本地运行方式为 GPT 主模型的 OpenAI 兼容接口；Qwen3 微调模型已预留为 `finetuned` 后端，但没有部署时不会被当成实际兜底。模型路由由 `AgentModelRouter` 管理，支持主备、一次重试、总步骤上限和总超时控制。

带 `order_id` 的请求，第一轮只能输出受控的 `collect_order_path`：

```json
{
  "action": "collect_order_path",
  "order_id": "756529302748",
  "reason": "先核对支付单、拼团关系和通知状态"
}
```

固定链采集完成后，模型才可以继续选择一个白名单工具，或者输出 `finish`。每轮只能输出一个 JSON 动作，动作仅允许：

```text
collect_order_path   触发固定订单链
call_tool            调用 8 个白名单只读工具之一
finish               输出结构化诊断结论
```

模型如果提前 `finish`、携带错误订单号、重复采集、输出非法 JSON，`DiagnosisGuard` 会拒绝并要求校正；持续失败才返回 `PARTIAL / MODEL_UNAVAILABLE` 或协议错误结果，绝不会回退为写操作。

### EvidenceLedger 是模型与事实之间的账本

每次工具调用都会产生 `ToolObservation`，包含工具名、受控参数、查询状态、返回数据、时间和耗时。模型最终引用的 `evidence_refs` 必须是账本中真实存在的记录。

`DiagnosisGuard` 在最终输出时还会检查：

```text
是否完成固定订单链
是否引用真实证据
高置信度是否有足够的真实证据
当前阶段、诊断码、下游验证是否一致
是否把不同业务对象错误合并
建议中是否出现退款、关单、改库、重发 MQ 等越权动作
```

模型不展示私有思维链。结果中仅保留模型后端、首个动作、简短任务原因和工作流状态，方便审计实际执行路径。

### Shadow 规则基准

`S_PAY_AGENT_DIAGNOSIS_MODE=shadow` 时，系统会在模型诊断完成后额外生成一份旧的确定性规则基准，仅比较阶段与诊断码。规则基准不覆盖模型结果；不一致时提示人工复核。Shadow 路径只生成结构化参考结果，不再额外调用旧 GPT 润色，因此不会产生无意义的重复模型费用。

### 模型配置

从 [.env.example](.env.example) 复制配置到本机 `.env`。常用模型路由如下：

```text
# 当前 GPT 主模型
S_PAY_AGENT_MODEL_PRIMARY=api
S_PAY_AGENT_MODEL_FALLBACK=none

# Qwen3 微调服务部署后，可切换为 Qwen 主、GPT 备
S_PAY_AGENT_MODEL_PRIMARY=finetuned
S_PAY_AGENT_MODEL_FALLBACK=api
```

`FINETUNED_LLM_*` 采用同样的 OpenAI 兼容协议。只要端点真正部署完成，切换模型不需要修改订单工作流。模型地址和密钥只从环境变量读取，不会写入代码、README、接口响应或日志。

## 2. Agent 具体如何查询订单

### 固定订单链

`OrderPathCollector` 不允许模型任意发挥查询顺序，而是沿真实交易关系依次采集：

```text
输入 order_id
  -> 查询商城 pay_order.order_id
  -> 查询 group_buy_order_list.out_trade_no
  -> 未命中时，按 group_buy_order_list.order_id 查询拼团内部订单
  -> 根据解析出的 out_trade_no 回查真实商城支付单
  -> 根据 team_id 查询 group_buy_order 团主单
  -> 查询同团全部 group_buy_order_list 与 notify_task
  -> 满足下游验证条件时查询消费审计、MQ、Java 服务健康
```

这里存在两个订单号：

```text
pay_order.order_id = group_buy_order_list.out_trade_no  商城支付单号
group_buy_order_list.order_id                            拼团内部订单号
```

运营输入拼团内部订单号时，固定链会先解析 `out_trade_no` 再回查商城支付单，因此不会把同一笔交易的两个编号错判为身份冲突。

### 八个白名单工具

工具由 `LiveDiagnosticTools` 实现。模型只看见工具名、用途与参数 Schema；真实 SQL 和内部 HTTP 地址只存在 Agent 进程内。

| 工具 | 只读数据源 | 查询目的 |
| --- | --- | --- |
| `query_pay_order` | `s-pay-mall.pay_order` | 查询商城支付单与订单终态 |
| `query_pay_orders_by_user` | 商城 MySQL | 用户仅提供 ID 时列出候选支付单 |
| `query_group_buy_order_items` | `group_buy_order_list` | 查询支付单、内部订单或团的拼团子单 |
| `query_group_buy_order` | `group_buy_order` | 查询团人数、团状态和有效时间 |
| `query_notify_tasks` | `notify_task` | 查询成团/退款通知及重试状态 |
| `query_consume_audit` | `mall_notify_consume_audit` | 精确查询商城 MQ 消费审计 |
| `query_queue_health` | RabbitMQ Management API | 查询允许队列的消费者、积压和 DLQ 快照 |
| `query_service_health` | Java Actuator | 查询拼团与商城服务健康状态 |

两库查询均使用参数化 `SELECT`。`ReadOnlyMySQLPool` 会直接拒绝非 `SELECT` 语句；Agent 的数据库账号也应只授予 `SELECT`。

### 消费审计如何证明下游闭环

拼团的 `notify_task` 已发送，只能证明“消息已投递”，不能证明商城已经处理。RabbitMQ 当前没有积压，也不能证明某一条历史消息曾成功消费。

商城因此新增 `mall_notify_consume_audit`，消费状态会记录为 `PROCESSING`、`SUCCEEDED` 或 `FAILED`，并保存重试次数和异常。关联必须同时匹配：

```text
source_notify_task_uuid + event_type + out_trade_no
```

这样可以避免同一个通知 UUID 下不同订单、成团事件与退款事件互相串证据。该表由商城 MQ 消费者写入；Agent 仅查询。对应迁移见 [V20260712__mall_notify_consume_audit.sql](../s-pay-mall-ddd/docs/dev-ops/mysql/sql/V20260712__mall_notify_consume_audit.sql)。

只有通知、审计 `SUCCEEDED`、商城订单终态和下游运行状态一致时，Agent 才返回 `CONFIRMED`。审计启用时间之前的历史订单会诚实返回 `HISTORICAL_UNVERIFIED`，不会伪造成完整闭环。

## 3. 安装、启动与 Vue 接入

```bash
cd s-pay-agent
python -m pip install -e .
python -m s_pay_agent.run_service
```

默认地址为 `http://127.0.0.1:8808`：`/` 是内置只读运维工作台，`/docs` 是 OpenAPI 文档。

商城 Vue 的 [OpsAgentView.vue](../group-buy-market-web/src/views/OpsAgentView.vue) 在 `/ops` 加载 Agent 工作台 iframe。它只检查 Agent 健康、展示容器、支持重连与独立打开，不直接查询订单或修改业务状态。

本地 `npm run dev` 会先检查 `127.0.0.1:8808/health`：健康时复用现有 Agent，不健康时通过 [dev.mjs](../group-buy-market-web/scripts/dev.mjs) 尝试启动 Agent。生产环境必须设置：

```text
VITE_AGENT_CONSOLE_URL=https://实际可访问的-agent-域名/
S_PAY_AGENT_UI_FRAME_ANCESTORS=https://商城前端域名
```

生产不能让用户浏览器访问自己的 `127.0.0.1:8808`；Vue 在缺少 `VITE_AGENT_CONSOLE_URL` 时会显示部署配置错误。iframe 两端都需要 HTTPS，避免混合内容被浏览器拦截。

## 4. 接口、结果与依赖状态

| 接口 | 用途 |
| --- | --- |
| `GET /health` | 只检查 Python Agent 进程是否存活 |
| `GET /ready` | 检查诊断闭环依赖是否可用 |
| `GET /info` | 查询已注册 Agent 元数据 |
| `GET /` | 内置只读运维工作台 |
| `POST /diagnose` | 返回结构化 `DiagnosisResult` |
| `POST /invoke` | 返回兼容文本诊断结果 |
| `POST /{agent_id}/invoke` | 指定 Agent 的兼容调用入口 |

`/internal/tools/*` 是 Agent 进程内部使用的受保护 POST 工具入口，故意不写进 OpenAPI。它们需要独立内部密钥，模型永远收不到其 URL 或凭证。

`POST /diagnose` 的结果重点字段如下：

| 字段 | 含义 |
| --- | --- |
| `outcome` | 总体结果，如 `DIAGNOSED`、`PARTIAL`、`NOT_FOUND` |
| `current_stage` | 当前卡在身份、支付、拼团、通知、退款或完成哪个阶段 |
| `diagnosis_code` | 便于程序检索的规范码 |
| `conclusion` | 面向运营人员的中文结论，先讲订单现在处于什么状态 |
| `direct_cause` | 由真实证据支持的直接原因 |
| `resolved_identity` | 自动关联出的商城单、内部单、团号、用户号 |
| `order_path` | 固定订单链每一步的查询状态和下游验证 |
| `evidence` | 模型实际引用的字段证据 |
| `missing_evidence` | 当前还不能证明的环节 |
| `execution_summary` | 模型后端、首动作、任务原因和工作流状态，不含思维链 |
| `shadow_comparison` | 模型结果与规则基准的对照 |
| `rendered_message` | `invoke` 可直接展示的通俗文本 |

### `/ready` 不是简单的存活检查

`/ready` 会逐项检查：

```text
mall_mysql                 商城 pay_order 核心库和字段
mall_consume_audit         消费审计表及精确关联字段
market_mysql               拼团子单、团主单、通知任务库和字段
rabbitmq                   Management API 和两条允许队列
consume_audit_enforcement  审计启用时间是否配置
group-buy-market           拼团服务 Actuator 健康状态
s-pay-mall                 商城服务 Actuator 健康状态
model-api / model-finetuned 模型配置状态
internal-tool-http         受保护内部工具通道
```

消费审计表缺失时，`mall_consume_audit` 会单独异常，不会误报“商城 MySQL 整体不可用”。MQ Management、商城健康地址或审计启用时间缺失时，订单数据仍可查询，但诊断只能显示 `PARTIAL` 或证据不足，不能宣称 `CONFIRMED`。

本地联调环境已完成上述依赖配置，`GET /ready` 当前返回 `ready`，各项为 `up`。

## 5. 配置与安全要求

最小配置模板见 [.env.example](.env.example)。需要提供：

- `s-pay-mall` 和 `group_buy_market` 各自的 MySQL `SELECT` 只读账号；
- RabbitMQ `15672` Management API 的只读监控账号，而不是 AMQP `5672` 业务端口；
- 拼团 `8091`、商城 `8080` 的 Actuator 健康地址；
- `V20260712__mall_notify_consume_audit.sql` 实际部署后的 UTC 时间；
- 一个 GPT/OpenAI 兼容模型；Qwen3 微调服务部署后再填 `FINETUNED_LLM_*`；
- 内部工具密钥 `S_PAY_AGENT_INTERNAL_TOOL_SECRET`。

生产环境还需要：

```text
S_PAY_AGENT_ENVIRONMENT=production
S_PAY_AGENT_AUTH_SECRET=...
S_PAY_AGENT_INTERNAL_TOOL_SECRET=...
```

调用受鉴权接口时需携带 Bearer Token 和 `X-Operator-Id`。工作台的 Token 只保存在页面内存，操作员 ID 仅保存在 session storage。任何密码、Token、模型密钥都不应写入仓库或文档。

## 6. 真实验收与测试

### 自动化验证

```bash
python -m compileall -q src
python -m pytest -q
```

当前 Agent 自动化测试已通过 `64 passed, 2 skipped`。测试覆盖模型首发 `collect_order_path`、第二轮证据回传、错误订单号、身份冲突、订单不存在、核心数据源不可用、非法模型 JSON、主备模型路由、总超时、消费审计三字段查询和 Shadow 行为。

### 真实订单验收

启动 Agent、两个 Java 服务、RabbitMQ Management 和模型后，可先执行：

```bash
python scripts/live_e2e.py --order-id YOUR_EXISTING_ORDER_ID
```

该脚本在 `/ready` 不是 `ready` 时停止，避免把缺少依赖的环境误验收为完整闭环。

审计上线后，使用真实业务入口创建成功、退款/取消、待支付或失败三类订单，再执行：

```bash
python scripts/verify_order_lifecycle.py \
  --completed-order-id POST_AUDIT_COMPLETED_ORDER \
  --refund-order-id POST_AUDIT_REFUND_ORDER \
  --pending-order-id POST_AUDIT_PENDING_OR_FAILED_ORDER \
  --require-shadow-match
```

已完成的本地真实验收包括：

| 场景 | 实际结果 |
| --- | --- |
| 成团成功内部单 `756529302748` | `ORDER_COMPLETED + CONFIRMED`，商城单 `672736153953`、团 `23404079` 的审计和终态一致 |
| 未支付取消内部单 `907245214921` | `REFUND_COMPLETED + CONFIRMED`，表示释放资源后的通知闭环，不代表支付宝资金退款 |
| 待支付内部单 `822498437760` | `PAYMENT_PENDING`，不会错误判断为已完成 |
| 历史订单 `685445615476` | `HISTORICAL_UNVERIFIED`，符合消费审计启用时间边界 |

还验证了受控失败消息会进入对应 DLQ，重发已成功的成团消息不会产生重复业务副作用：商城订单仍为 `DEAL_DONE`，消费审计仍为 `SUCCEEDED`，`attempt_count=1`。

### 真实本地性能数据

压测脚本为 [run_live_benchmarks.py](scripts/run_live_benchmarks.py)，完整环境、原始结果和计算方式见 [讲解/压测.md](讲解/压测.md)。数据来自本地联调，不能等同于生产容量：

| 指标 | 实际结果 |
| --- | --- |
| 营销聚合接口 | 5 并发、20 次请求，成功率 `100%`，`40.02 QPS`，P50 `15.97ms` |
| Redisson 同团锁单 | 12 并发，`105.53 QPS`，目标 3 人，最终持久化 `3/3`，无超卖 |
| GPT 全链路诊断 | 3 次成功率 `100%`，P50 `12.09s`，首动作均为 `collect_order_path` |

十秒级模型诊断适合运营排障，不应该放在支付、锁单等交易主链路。

## 7. 已实现与未实现边界

**已实现：** 模型首发受控动作、固定订单链、两库只读查询、消费审计精确关联、RabbitMQ 队列只读检查、Java 健康检查、中文结果、Shadow 对照、MQ 重试/DLQ/幂等消费验证，以及 Vue `/ops` 工作台入口。

**未实现或不应夸大：** Agent 不执行自动修复；Qwen3/QLoRA 仅有 OpenAI 兼容协议和模型路由预留，未部署时不属于实际兜底；已付款的支付宝真实资金退款仍需在沙箱完成付款后单独验收；小规模本地压测不代表生产级高并发容量。

## 8. 相关文档

- [Agent 全流程讲解](讲解/讲解.md)
- [真实订单闭环上线验收](docs/真实订单闭环上线验收.md)
- [真实测试与压测记录](讲解/压测.md)
- [项目根 README：完整交易系统说明](../README.md)

[docs/Qwen3模型驱动运维Agent执行步骤.md](docs/Qwen3模型驱动运维Agent执行步骤.md) 是早期方案记录，不是当前运行时依据。当前实现以本 README、`讲解/讲解.md` 和实际代码中的 `ModelDrivenDiagnosisService`、`OrderPathCollector`、`EvidenceLedger`、`DiagnosisGuard` 为准。
