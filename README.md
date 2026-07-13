# 高并发拼团交易与智能运维系统

> 一个将拼团营销、支付商城、可靠异步通知和 GPT 驱动只读订单诊断串在一起的微服务项目。
>
> 用户侧完成“看活动、参团、支付、成团、发货/退款”；运营侧输入一个订单号，即可由模型下发受控采集任务，沿支付、拼团、通知、MQ 消费和商城终态自动核对证据，并返回一段能直接看懂的中文结论。

**最后更新：2026-07-13**

---

## 1. 项目解决什么问题

拼团交易不是“创建一张订单”这么简单。一次正常交易要经过营销试算、库存占位、支付、拼团结算、跨服务通知和商城最终履约；任何一个环节失败，都可能留下“用户已支付但团未成”“团已成但商城未结算”“MQ 已投递但消费者处理失败”这类需要人工排障的问题。

本项目将这条业务链拆成两个独立 Java 微服务，并增加一个 Python Agent 作为**只读运维旁车**：

```text
用户侧：快速、正确地完成拼团交易
运营侧：基于真实证据定位订单卡在支付、拼团、通知还是下游消费
```

项目不是让大模型直接访问数据库或执行修复动作。模型只负责下发受控诊断命令和组织通俗结论；固定工作流负责只读查询；`Guard` 和证据账本负责限制模型不能越过交易安全边界。

---

## 2. 总体架构

```text
                         ┌─────────────────────────────────────┐
                         │         Vue3 + TypeScript + Vite     │
                         │ 商品页 / 拼团页 / 登录 / 支付 / /ops │
                         └─────────────────┬───────────────────┘
                                           │ HTTP
                    ┌──────────────────────┴──────────────────────┐
                    │                                             │
        ┌───────────▼───────────┐                     ┌───────────▼───────────┐
        │ s-pay-mall-ddd : 8080 │                     │ group-buy-market:8091 │
        │ 支付商城、订单、发货   │  HTTP 同步交易调用   │ 拼团试算、锁单、结算    │
        └───────────┬───────────┘◄───────────────────►└───────────┬───────────┘
                    │                                              │
                    │ 消费成团/退款通知                            │ 本地通知任务、补偿投递
                    └──────────────────────┬───────────────────────┘
                                           ▼
                                    RabbitMQ 业务队列
                                           │
                    ┌──────────────────────┴───────────────────────┐
                    │                                               │
       ┌────────────▼────────────┐                    ┌────────────▼────────────┐
       │ s-pay-mall MySQL         │                    │ group_buy_market MySQL   │
       │ pay_order                │                    │ 团主单、子单、通知任务    │
       │ mall_notify_consume_audit│                    │ 活动、优惠、标签          │
       └─────────────────────────┘                    └─────────────────────────┘

运营诊断链路：
Vue /ops -> s-pay-agent :8808 -> GPT 首发受控命令 -> 固定只读工作流
                              -> 两库 / RabbitMQ Management / Java Health
                              -> EvidenceLedger -> GPT 中文结论 -> 工作台展示
```

### 2.1 服务职责

| 服务/模块 | 主要职责 | 默认本地端口 |
| --- | --- | --- |
| `group-buy-market` | 拼团活动试算、营销规则、锁单、成团结算、通知任务与补偿 | `8091` |
| `s-pay-mall-ddd` | 微信登录、商品/订单、支付宝支付、接收拼团通知、发货/关闭订单 | `8080` |
| `group-buy-market-web` | Vue 用户端，以及 `/ops` 运维诊断入口 | Vite 默认 `5173`，被占用时自动递增 |
| `s-pay-agent` | FastAPI 只读订单诊断、GPT 编排、证据展示与依赖巡检 | `8808` |
| MySQL / Redis / RabbitMQ | 交易持久化、资格与库存并发控制、跨服务异步通知 | 按环境配置 |

### 2.2 DDD 六层结构

两个 Java 服务都按相同的职责方向拆分，核心业务规则不依赖 Controller、MyBatis 或 MQ：

```text
trigger          HTTP Controller / Job / Rabbit Listener，处理入口
api              DTO、RPC 契约、统一响应
domain           聚合、领域服务、策略、责任链、仓储接口
infrastructure   MyBatis Mapper、Repository、Redis、MQ、外部 HTTP 实现
types            通用异常、枚举、责任链/策略树基础框架
app              Spring Boot 启动、配置、Actuator、线程池
```

这样做的直接收益是：营销规则、订单状态和可靠通知可以独立演进；更换持久化实现或接入方式时，不需要把交易规则散落到 Controller 中重写。

---

## 3. 代码目录

```text
group-buy-market-Microservice/
├── group-buy-market-api/             拼团 API 契约与 DTO
├── group-buy-market-domain/          拼团试算、锁单、结算领域逻辑
├── group-buy-market-infrastructure/  MyBatis、Redis、RabbitMQ、DCC 等适配实现
├── group-buy-market-trigger/         拼团 HTTP 接口、定时补偿任务
├── group-buy-market-app/             拼团服务启动与运行配置
├── s-pay-mall-ddd/                   支付商城 DDD 多模块工程
│   ├── s-pay-mall-ddd-domain/        登录、订单、发货、消费结算规则
│   ├── s-pay-mall-ddd-infrastructure/ MyBatis、MQ、外部服务适配
│   ├── s-pay-mall-ddd-trigger/       支付回调、MQ 监听、定时任务
│   └── s-pay-mall-ddd-app/           商城应用与 Mapper
├── group-buy-market-web/             Vue3 用户端与 /ops 入口
├── s-pay-agent/                      FastAPI + GPT 的只读诊断旁车
│   ├── src/s_pay_agent/agent_runtime/ 模型编排、Guard、证据账本、订单路径
│   ├── src/s_pay_agent/tools/         参数化只读查询工具
│   ├── src/s_pay_agent/web/           Agent 内置运维工作台
│   ├── scripts/                       真实闭环和压测脚本
│   └── 讲解/                          Agent 设计与压测记录
└── docs/                              Prometheus/Grafana、部署与其他说明
```

---

## 4. 用户交易主链路

### 4.1 一张图看懂

```text
打开商品页
  -> 策略树试算拼团价和资格
  -> 创建商城待支付单 + 向拼团服务锁单
  -> 支付宝支付回调
  -> 拼团服务结算个人订单并推进团进度
  -> 满员后创建通知任务
  -> RabbitMQ 发送 TEAM_SUCCESS / TEAM_REFUND
  -> 商城消费者幂等处理、更新订单终态、记录消费审计
  -> 发货等下游事件处理
```

交易同步路径使用 HTTP，跨服务的最终通知使用 RabbitMQ。这样支付/锁单的请求能及时得到结果，通知、发货等耗时或可重试环节则通过消息解耦。

### 4.2 营销试算：策略树而不是大量 `if/else`

商品页调用拼团试算接口后，`DefaultActivityStrategyFactory` 组装策略树，入口是 `RootNode`，依次经过参数校验、路由、活动与商品加载、标签校验和结果包装。

`MarketNode` 会并行准备互不依赖的数据：一条任务查询活动和优惠规则，另一条任务查询商品信息；随后按 `marketPlan` 从 Spring Bean Map 中选择计算器。当前规则包括：

| 规则 | 计算方式 | 典型实现 |
| --- | --- | --- |
| 直减 | 原价减固定金额 | `ZJCalculateService` |
| 满减 | 达到门槛后减免 | `MJCalculateService` |
| 折扣 | 原价乘折扣率 | `ZKCalculateService` |
| N 元购 | 直接使用活动固定价 | `NCalculateService` |

人群活动不会只依赖前端隐藏按钮。`TagNode` 会继续通过 Redis BitSet 判断用户资格，输出“是否可见”和“是否可下单”两个结果。新增一种营销玩法时，通常只需新增一个计算器和配置，不需要修改已有计算分支。

关键源码：

- [策略树工厂](group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/trial/factory/DefaultActivityStrategyFactory.java)
- [试算核心节点](group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/trial/node/MarketNode.java)
- [多线程策略路由骨架](group-buy-market-types/src/main/java/cn/bugstack/types/design/framework/tree/AbstractMultiThreadStrategyRouter.java)

### 4.3 锁单与防超卖：先快后准，多层兜底

用户点击参团时，商城创建待支付订单，并通过 HTTP 请求拼团服务执行锁单。锁单链路的目标不是立刻扣减最终库存，而是在支付前先获得一个可靠席位，避免团已满仍允许用户付款。

```text
活动可用性/人群资格/限购校验
  -> Redis BitMap 快速过滤资格
  -> Redis INCR 原子预占库存
  -> Redisson 分布式锁保护多实例临界区
  -> 数据库唯一约束和 CAS 乐观锁最终兜底
  -> 写入拼团子单与团主单进度
```

当 Redis 已占位而数据库写入失败时，Recovery 计数器用于回补已占坑位，防止长期虚占。责任链将活动有效期、用户限购等规则拆开，避免单个巨型服务承载全部判断。

关键源码：

- [锁单领域服务](group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/service/lock/TradeLockOrderService.java)
- [锁单规则工厂](group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/service/lock/factory/TradeLockRuleFilterFactory.java)
- [Redis/Redisson 适配](group-buy-market-infrastructure/src/main/java/cn/bugstack/infrastructure/redis/RedissonService.java)

### 4.4 支付与拼团结算

商城侧负责创建支付单、对接支付宝支付和处理支付回调。支付成功后，商城通过 HTTP 调用拼团侧结算接口；拼团服务将锁单状态推进为已支付，使用结算责任链校验活动、支付单号和团状态，并通过聚合更新团人数。

这里要区分两个订单号：

```text
group_buy_order_list.order_id       拼团内部订单号
group_buy_order_list.out_trade_no   商城支付单号
pay_order.order_id                  商城支付单号
```

这个映射既是交易联动的关键，也是 Agent 诊断时不能把“同一笔业务的两个订单号”误判为冲突的原因。

关键源码：

- [商城订单服务](s-pay-mall-ddd/s-pay-mall-ddd-domain/src/main/java/cn/bugstack/domain/order/service/OrderService.java)
- [拼团结算服务](group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/service/settlement/TradeSettlementOrderService.java)
- [结算聚合](group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/model/aggregate/GroupBuyTeamSettlementAggregate.java)

### 4.5 可靠通知、补偿与最终消费

当团成或退款条件满足时，拼团服务先记录 `notify_task`，再通过通知出口发送 HTTP 或 MQ 消息。失败任务由 `GroupBuyNotifyJob` 定期扫描补偿；任务抢占使用 Redisson 锁，避免多实例同时重复执行同一批补偿。

RabbitMQ 是跨服务通知通道。商城侧的 `TeamSuccessTopicListener` 和 `RefundSuccessTopicListener` 接收事件，使用最多 3 次重试，失败后按不同事件的固定 routing key 投递死信交换机：

```text
TEAM_SUCCESS -> error.topic.team_success -> 成团 DLQ
TEAM_REFUND  -> error.topic.team_refund  -> 退款 DLQ
```

这样成团和退款消息不会因空 routing key 或共用错误路由而丢失。消息消费不是只靠“try/catch 后打印日志”判断成功，商城还会写入消费审计表，后续由 Agent 作为闭环证据读取。

关键源码：

- [通知补偿任务](group-buy-market-trigger/src/main/java/cn/bugstack/trigger/job/GroupBuyNotifyJob.java)
- [消费者重试与 DLQ 配置](s-pay-mall-ddd/s-pay-mall-ddd-trigger/src/main/java/cn/bugstack/trigger/config/TeamNotificationRabbitListenerConfig.java)
- [成团消费者](s-pay-mall-ddd/s-pay-mall-ddd-trigger/src/main/java/cn/bugstack/trigger/listener/TeamSuccessTopicListener.java)
- [退款消费者](s-pay-mall-ddd/s-pay-mall-ddd-trigger/src/main/java/cn/bugstack/trigger/listener/RefundSuccessTopicListener.java)

---

## 5. 消费审计：让“消息发出”变成“消息已被证明处理”

`notify_task.notify_status=1` 只能证明拼团服务已经发送通知，不能证明商城最终消费成功；RabbitMQ 当前队列没有积压，也不能反向证明一条历史消息曾被正常处理。

因此商城增加 `mall_notify_consume_audit`，记录消息消费者的处理过程：

```text
PROCESSING -> SUCCEEDED
           -> FAILED（记录错误和重试次数）
```

审计的幂等关联键不是单一订单号，而是：

```text
source_notify_task_uuid + event_type + out_trade_no
```

这三个字段可区分同一通知任务中的不同订单，也能区分同一个支付单对应的成团与退款事件，避免诊断时串单。建表脚本见 [V20260712__mall_notify_consume_audit.sql](s-pay-mall-ddd/docs/dev-ops/mysql/sql/V20260712__mall_notify_consume_audit.sql)。

消费者先为每一笔支付单写入 `PROCESSING`，业务成功后更新为 `SUCCEEDED`；异常时写 `FAILED` 并继续抛出异常，交给 RabbitMQ 重试/DLQ 机制处理。Repository、MyBatis Mapper 和唯一索引均使用相同的三字段约束。

---

## 6. GPT 驱动的只读订单诊断 Agent

### 6.1 为什么需要 Agent

传统运维遇到“订单为什么没有完成”通常要跨两个数据库、MQ 管理台和两个服务日志手动查找。这个项目把固定排障顺序固化为工作流，并让 GPT 在真实证据基础上做归因和中文表达。

Agent 的定位是**诊断旁车**，不是自动修复器。它不会退款、关单、改数据库、重发 MQ、变更 DCC，也不会将 SQL、数据库密码、内部工具地址或密钥提供给模型。

### 6.2 从运营问题到诊断结果的完整流程

```text
运营输入 order_id
  -> POST /diagnose
  -> 第一轮 GPT 只能输出 collect_order_path
  -> OrderPathCollector 执行固定只读订单链
  -> 每次查询写入 EvidenceLedger
  -> 真实证据、订单路径和缺失项回传第二轮 GPT
  -> GPT 可补充白名单查询，或输出 finish 诊断
  -> DiagnosisGuard 校验事实、安全和规范码
  -> 返回 DiagnosisResult + 通俗中文 rendered_message
  -> 内置工作台显示结论、证据、缺失项和人工建议
```

这不是“先写死一批查询，再让模型补一句话”。带 `order_id` 的请求，第一轮必须由模型下发 `collect_order_path`；模型如果跳过固定订单链直接 `finish`、给出不一致订单号或重复采集，`DiagnosisGuard` 会拒绝该动作并要求校正。

模型输出的动作协议被限制为三类：

```json
{
  "action": "collect_order_path",
  "order_id": "756529302748",
  "reason": "先核对支付单、拼团关系和通知状态"
}
```

```json
{
  "action": "call_tool",
  "tool": "query_notify_tasks",
  "arguments": {"team_id": "23404079"},
  "reason": "需要确认成团通知是否已发送"
}
```

```json
{
  "action": "finish",
  "diagnosis": {
    "current_stage": "COMPLETION",
    "diagnosis_code": "ORDER_COMPLETED",
    "conclusion": "订单已完成，商城已成功消费成团通知。",
    "direct_cause": "消费审计和商城订单终态均与成团通知一致。"
  }
}
```

系统不保存或展示模型私有思维链，只记录模型后端、首个受控动作、简短任务原因和工作流完成状态，用于审计“模型是否真的下发了采集任务”。

关键源码：

- [模型驱动编排器](s-pay-agent/src/s_pay_agent/agent_runtime/orchestrator.py)
- [订单固定采集链](s-pay-agent/src/s_pay_agent/agent_runtime/order_path.py)
- [证据账本](s-pay-agent/src/s_pay_agent/agent_runtime/evidence_ledger.py)
- [动作与事实 Guard](s-pay-agent/src/s_pay_agent/agent_runtime/guard.py)
- [规范诊断码](s-pay-agent/src/s_pay_agent/canonical_codes.py)

### 6.3 固定订单链到底怎么查

Agent 的工作流按正常交易关系顺序查询，而不是根据模型生成任意 SQL：

```text
输入 order_id
  -> 先按商城支付单号查 pay_order
  -> 查 group_buy_order_list.out_trade_no
  -> 未命中时再按拼团内部 group_buy_order_list.order_id 查
  -> 使用解析出的 out_trade_no 回查真实商城支付单
  -> 取得 team_id 后查询 group_buy_order 团主单
  -> 查询同团全部子单与 notify_task
  -> 需要下游验证时查 mall_notify_consume_audit
  -> 查询 RabbitMQ Management 队列快照和两个 Java 健康端点
```

固定链完成后，即使订单不存在、身份冲突或核心数据源不可用，已拿到的证据也会先回传 GPT，再由 Guard 限制模型使用正确的规范码。这保证页面既有可靠结构化状态，也有运营能理解的说明。

### 6.4 八个白名单只读工具

模型只能看到工具用途和参数 Schema，真正的查询由受保护的 `/internal/tools/*` 接口执行。MySQL 使用参数化 `SELECT`，读库连接拒绝非 `SELECT` 语句。

| 工具 | 数据源 | 作用 |
| --- | --- | --- |
| `query_pay_order` | 商城 MySQL | 按商城支付单号查 `pay_order` |
| `query_pay_orders_by_user` | 商城 MySQL | 按用户列出有限数量的候选支付单 |
| `query_group_buy_order_items` | 拼团 MySQL | 按支付单号、内部订单号或团号查子单 |
| `query_group_buy_order` | 拼团 MySQL | 查团主单、目标人数和完成进度 |
| `query_notify_tasks` | 拼团 MySQL | 查成团/退款通知任务、状态和重试信息 |
| `query_consume_audit` | 商城 MySQL | 用通知 UUID、事件类型、支付单号三条件查消费审计 |
| `query_queue_health` | RabbitMQ Management API | 查白名单业务队列的消费者与积压快照 |
| `query_service_health` | Java Actuator | 查拼团服务与商城服务健康状态 |

MQ 和健康检查是下游辅助证据。它们不可用时，Agent 会显示下游验证不足，而不会错误地把两库订单查询也标成不可用。

### 6.5 EvidenceLedger、Guard 与 Shadow 对照

`EvidenceLedger` 将每次查询保存为不可伪造的 `ToolObservation`：工具名、受控参数、状态、返回数据、耗时和观测时间。模型最终引用的 `evidence_refs` 必须来自账本中真实存在的 Observation。

`DiagnosisGuard` 负责最后一道约束：

```text
校验模型动作协议
  -> 校验证据引用和高置信度证据
  -> 校验诊断码、当前阶段、身份关系
  -> 校验下游状态和商城订单终态是否一致
  -> 拦截“退款、关单、改库、重发消息”等越权建议
```

`shadow` 模式会同时计算一份旧的确定性规则基准，只比较结构化阶段和诊断码；不再额外调用旧 GPT 润色，避免重复模型成本。模型结果与规则基准不一致时，工作台会提示人工复核，规则基准不会覆盖模型结论。

### 6.6 什么情况下才算完整闭环

对于审计上线后的成团或退款订单，只有下列证据一致时才返回 `CONFIRMED`：

```text
拼团通知任务已发送
  + 对应 source_notify_task_uuid / event_type / out_trade_no 的审计为 SUCCEEDED
  + 商城订单达到匹配终态
  + MQ 管理台与 Java 健康检查可读取
```

常见边界如下：

| 结果 | 含义 |
| --- | --- |
| `CONFIRMED` | 审计成功，商城终态与成团或退款事件相符 |
| `HISTORICAL_UNVERIFIED` | 通知发生在消费审计启用之前，不能反向伪造历史闭环 |
| `PARTIAL` | 消费审计缺失、下游检查失败、模型不可用或证据不足 |
| `PAYMENT_PENDING` | 订单仍在等待支付，尚未进入成团通知消费阶段 |
| `IDENTITY_CONFLICT` | 输入标识确实对应多个不一致的业务对象，需要人工核对 |

注意：未支付超时取消表示订单和资源释放，不应被表述为“支付宝资金退款”。Agent 已针对该场景做了中文文案归一化。

---

## 7. 运维工作台与前端集成

商城 Vue 新增 `/ops` 页面，由 [OpsAgentView.vue](group-buy-market-web/src/views/OpsAgentView.vue) 提供入口。它只负责 Agent 存活检查、iframe 容器、重新连接和独立打开，不参与业务订单读写：

```text
Vue /ops
  -> 检查 Agent /health
  -> iframe 加载 Agent 内置工作台
  -> 内置工作台调用 /ready、/info、/diagnose
```

本地开发执行 `npm run dev` 时，[dev.mjs](group-buy-market-web/scripts/dev.mjs) 会先检查 `127.0.0.1:8808/health`：

- Agent 已健康：复用现有进程；
- Agent 未启动：使用可用 Python 环境拉起 Agent；
- 退出 Vite：只关闭本次脚本自己拉起的 Agent，不误杀之前运行的进程。

生产环境必须配置：

```text
VITE_AGENT_CONSOLE_URL=https://实际可访问的-agent-域名/
```

未配置时页面会明确提示，而不会将访问者浏览器的 `127.0.0.1:8808` 误当作服务器地址。生产还需要配置 Agent 的 `S_PAY_AGENT_UI_FRAME_ANCESTORS`，并使用 HTTPS，避免 iframe 和混合内容问题。

Agent 内置工作台展示：依赖状态、关联身份、固定订单链状态、通俗结论、规范码、字段证据、缺失证据、人工建议、执行摘要和 Shadow 对照。原始 JSON 保留给技术排障，界面同时把工具名和状态翻译为中文给运营人员使用。

---

## 8. 数据与状态设计

### 8.1 核心业务表

| 数据库 | 表 | 用途 |
| --- | --- | --- |
| `group_buy_market` | `group_buy_activity` / `group_buy_discount` / `sc_sku_activity` / `sku` | 活动、优惠、商品和渠道映射 |
| `group_buy_market` | `group_buy_order` | 团主单，记录目标人数、完成数、有效期和团状态 |
| `group_buy_market` | `group_buy_order_list` | 用户参团子单，关联内部订单号和商城支付单号 |
| `group_buy_market` | `notify_task` | 成团或退款通知任务及重试信息 |
| `s-pay-mall` | `pay_order` | 商城支付订单、支付时间和商城状态机 |
| `s-pay-mall` | `mall_notify_consume_audit` | MQ 消费状态、次数、错误和精确关联键 |

商城订单典型状态为：

```text
CREATE -> PAY_WAIT -> PAY_SUCCESS -> MARKET -> DEAL_DONE
PAY_WAIT -> CLOSE
```

最终状态仍以实际业务事件为准。Agent 只读取状态和证据，不尝试将订单强行推进到某个状态。

### 8.2 动态配置、监控与日志

拼团服务通过 `@DCCValue` 与扳手配置组件承接降级开关、灰度范围、黑名单和缓存开关等配置；业务代码通过 `DCCService` 读取，避免散落硬编码。

拼团服务接入 Spring Boot Actuator 与 Micrometer Prometheus Registry，Prometheus/Grafana 部署示例位于 [docs/dev-ops](docs/dev-ops)。日志通过 Logstash Encoder 输出结构化日志，便于后续 ELK 检索。Agent 还会读取两个 Java 服务的 `/actuator/health`，将服务存活状态一起放进订单诊断证据中。

---

## 9. 技术栈

| 分类 | 技术 |
| --- | --- |
| 后端交易 | Java 8、Spring Boot 2.7、MyBatis、MySQL、Guava |
| 缓存与并发 | Redis、Redisson、BitMap、原子计数、分布式锁、数据库 CAS |
| 异步与可靠性 | RabbitMQ、本地通知任务、补偿 Job、重试、DLQ、幂等消费审计 |
| 前端 | Vue 3、TypeScript、Vite、iframe 运维入口 |
| Agent | Python 3.11+、FastAPI、Pydantic、HTTPX、AIOMySQL、GPT/OpenAI 兼容接口 |
| 可观测性 | Spring Actuator、Prometheus、Grafana、Logstash/ELK、RabbitMQ Management API |
| 外部能力 | 微信扫码登录、支付宝支付、Docker/Compose 部署示例 |

Qwen3 微调模型已预留为 OpenAI 兼容的 `finetuned` 后端。当前运行链路以 GPT 主模型为准；待 Qwen3 服务实际部署后，只需补齐 `FINETUNED_LLM_*` 环境变量并调整主备路由，无需改动订单工作流代码。

---

## 10. 本地启动

### 10.1 前置依赖

准备 MySQL、Redis、RabbitMQ，并按各服务的 `application-dev.yml` 填写连接信息。Agent 使用的两个 MySQL 账号必须仅有 `SELECT` 权限；RabbitMQ 使用 Management API 的只读监控账号，不能发布、消费或修改队列。

复制 [s-pay-agent/.env.example](s-pay-agent/.env.example) 为本地 `.env`，填写：

```text
两库 SELECT 账号
RabbitMQ Management URL / 只读账号
拼团与商城 Actuator 健康地址
消费审计上线时间
GPT/OpenAI 兼容接口配置
内部只读工具密钥
```

密钥只存在本机环境变量，不应提交到仓库、README、诊断结果或日志。

### 10.2 启动顺序

```powershell
# 1. 启动拼团服务
mvn -pl group-buy-market-app -am spring-boot:run

# 2. 另开终端，启动支付商城
cd s-pay-mall-ddd
mvn -pl s-pay-mall-ddd-app -am spring-boot:run

# 3. 另开终端，启动 Agent
cd ..\s-pay-agent
python -m pip install -e .
python -m s_pay_agent.run_service

# 4. 另开终端，启动 Vue
cd ..\group-buy-market-web
npm install
npm run dev
```

开发时第 3 步可以省略，`npm run dev` 会尝试复用或拉起 Agent；但单独启动 Agent 更便于查看诊断和模型日志。

常用健康检查：

```powershell
curl http://127.0.0.1:8091/actuator/health
curl http://127.0.0.1:8080/actuator/health
curl http://127.0.0.1:8808/health
curl http://127.0.0.1:8808/ready
```

`/health` 仅代表 Agent Python 进程存活；`/ready` 会继续检查商城核心库、消费审计表、拼团库、RabbitMQ Management、审计启用时间、两个 Java 服务、模型配置和内部只读工具通道。2026-07-13 本地联调实测 `/ready` 返回 `ready`，上述依赖均为 `up`。

### 10.3 调用诊断接口

```powershell
curl.exe -X POST http://127.0.0.1:8808/diagnose `
  -H "Content-Type: application/json" `
  -H "X-Operator-Id: local-operator" `
  -d '{"message":"订单现在处于什么状态？","order_id":"756529302748"}'
```

可直接访问 Vue 的 `/ops` 页面，也可以访问 `http://127.0.0.1:8808/` 使用 Agent 内置工作台。

---

## 11. 验证、真实闭环与压测记录

### 11.1 已执行的自动化验证

```powershell
cd s-pay-agent
python -m compileall -q src
python -m pytest -q

cd ..\group-buy-market-web
npm run type-check
npm run build
```

本次 Agent 自动化测试结果为 `64 passed, 2 skipped`；商城消费审计相关单元测试为 `5 passed, 0 failure, 0 error`；Vue 类型检查与构建均已通过。

### 11.2 真实订单闭环验收

已在审计上线后通过真实业务链路创建并保留以下订单：

| 场景 | 订单/团 | Agent 结果 | 验证重点 |
| --- | --- | --- | --- |
| 成团成功 | 内部单 `756529302748`，商城单 `672736153953`，团 `23404079` | `ORDER_COMPLETED` + `CONFIRMED` | 通知、审计 `SUCCEEDED`、商城 `DEAL_DONE` 一致 |
| 未支付取消 | 内部单 `907245214921`，商城单 `959289812880` | `REFUND_COMPLETED` + `CONFIRMED` | 释放资源与通知消费闭环；不是资金退款 |
| 待支付 | 内部单 `822498437760` | `PAYMENT_PENDING` | 不错误进入下游通知结论 |
| 历史订单 | `685445615476` | `HISTORICAL_UNVERIFIED` | 审计上线前的订单不伪造完整闭环 |

MQ 还验证了受控异常消息进入对应 DLQ，以及重发已成功成团消息不会造成重复业务副作用：商城订单保持 `DEAL_DONE`，审计保持 `SUCCEEDED`，`attempt_count=1`。

可复现的生命周期校验：

```powershell
cd s-pay-agent
python scripts/verify_order_lifecycle.py `
  --completed-order-id 756529302748 `
  --refund-order-id 907245214921 `
  --pending-order-id 822498437760 `
  --require-shadow-match
```

### 11.3 本地联调性能数据

以下均来自真实运行的本地联调，不把小规模结果包装成生产级高并发结论：

| 项目 | 实际样本 | 结果 |
| --- | --- | --- |
| 营销聚合接口 | 5 并发、20 次请求 | 成功率 `100%`，`40.02 QPS`，P50 `15.97ms` |
| Redisson 同团锁单 | 12 并发 | `105.53 QPS`，目标 3 人，最终持久化 `3/3`，无超卖 |
| GPT 全链路订单诊断 | 3 次真实诊断 | 成功率 `100%`，P50 `12.09s`，每次首动作均为 `collect_order_path` |

压测脚本和原始记录见 [s-pay-agent/讲解/压测.md](s-pay-agent/讲解/压测.md) 与 [run_live_benchmarks.py](s-pay-agent/scripts/run_live_benchmarks.py)。GPT 诊断的十秒级延迟适用于运维排障，不应放在支付、锁单等用户交易主链路上。

---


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



## 12. 安全边界与当前限制

### 已实现

- Agent 对两库使用只读账号，查询只允许参数化 `SELECT`。
- 模型只能产生受控动作，不能写 SQL、调用任意 URL 或获取凭证。
- 消费审计使用通知 UUID、事件类型、支付单号三字段避免串单。
- RabbitMQ 消费具备重试、死信路由和审计幂等判断。
- `/ready` 分别报告商城支付库和消费审计表，避免一个可选闭环证据缺失被误报为整库故障。
- 模型不可用、协议非法或超时时返回可解释的 `PARTIAL / MODEL_UNAVAILABLE`，不会伪造结论或触发补偿。

### 明确不做

- Agent 不退款、不关单、不补发消息、不改订单、不写数据库。
- 真实已付款的支付宝资金退款仍需在支付宝沙箱完成付款后单独验收；当前“未支付取消”不能宣传为已验证资金退款。
- Qwen3/QLoRA 后端仅完成协议预留，尚未部署时不能宣称已承担生产兜底。
- 商城的 `ProductRPC` 当前返回固定商品示例，真实商品中心 RPC 尚未接入。
- 本地 5~12 并发数据用于功能和一致性验证，不等同于生产容量压测。

---

## 13. 适合答辩或面试的一分钟介绍

这是一个按 DDD 分层拆分的拼团交易系统，拼团侧用策略树承载优惠试算、责任链承载锁单和结算校验，结合 Redis BitMap、INCR、Redisson 锁和数据库 CAS 处理资格、库存与并发防超卖。支付商城与拼团服务通过 HTTP 完成同步交易协作，通过 RabbitMQ 完成成团、退款等异步通知，并用本地通知任务、补偿 Job、重试和 DLQ 提升消息可靠性。

在此基础上，项目额外实现了 GPT 驱动的只读订单诊断 Agent：模型首轮下发固定订单链采集命令，Python 工作流从两库、消费审计、RabbitMQ Management 和服务健康端点收集真实证据，再由模型输出运营人员能理解的结论。`EvidenceLedger`、`Guard` 和规范诊断码保证模型无法越权或编造证据；消费审计通过“通知 UUID + 事件类型 + 支付单号”实现精确幂等与下游闭环证明。

---

## 14. 相关文档

- [Agent 详细设计与工作流](s-pay-agent/讲解/讲解.md)
- [Agent 真实测试与压测记录](s-pay-agent/讲解/压测.md)
- [真实订单闭环上线验收](s-pay-agent/docs/真实订单闭环上线验收.md)
- [拼团业务链路总讲解](讲解/全项目功能链路一本通.md)
- [Prometheus/Grafana 部署示例](docs/dev-ops)

旧的 [Qwen3 模型驱动运维 Agent 执行步骤](s-pay-agent/docs/Qwen3模型驱动运维Agent执行步骤.md) 是早期方案记录，不是当前运行时依据；当前实现以本 README 和 `s-pay-agent/讲解/讲解.md` 的 GPT 模型首发、固定只读工作流、Guard 与 Shadow 行为为准。
