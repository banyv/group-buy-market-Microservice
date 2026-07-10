# 拼团交易智能运维 Agent 实现流程

这份文档说明 `s-pay-agent` 下一步怎么从“骨架”扩展成真正的拼团交易智能运维助手。

当前状态：只完成 Python Agent 服务骨架和 `order_ops_agent` 占位响应。

当前不会做的事：

- 不调用 Java 接口。
- 不连接 MySQL。
- 不连接 Redis。
- 不连接 RabbitMQ。
- 不自动发起查单、重试、退款、DCC 修改等有副作用动作。

## 1. 总体定位

`s-pay-agent` 是旁路服务，不替代现有 Java 微服务。

推荐架构：

```text
运营人员 / Chat 页面
  -> s-pay-agent FastAPI
  -> order_ops_agent
  -> tools
       -> Java HTTP API
       -> MySQL readonly query
       -> Redis readonly query
       -> RabbitMQ status query
       -> project docs/source reader
```

Java 侧继续负责真实业务：

```text
group-buy-market-*：拼团营销、锁单、结算、退款逆向、通知补偿
s-pay-mall-ddd：商城登录、支付、订单、支付宝退款、微信登录
```

Python Agent 只负责排查、解释、建议和在人工确认后调用安全动作。

## 2. 第一阶段：订单排查 Agent

目标：用户输入 `userId`、`orderId` 或 `outTradeNo` 后，Agent 能说明订单卡在哪一步。

调用链：

```text
用户问题
  -> parse_order_identity
  -> query_pay_order
  -> query_market_trade_order
  -> query_notify_task
  -> summarize_order_status
```

建议工具：

```text
query_pay_order(order_id)
query_pay_orders_by_user(user_id)
query_group_buy_order(out_trade_no)
query_group_buy_order_list(out_trade_no)
query_notify_task(out_trade_no | team_id)
```

输出格式：

```text
订单结论：卡在支付回调/拼团结算/成团通知/退款 MQ/支付宝退款
当前状态：pay_order.status = xxx，拼团订单状态 = xxx
证据：查到了哪些表、哪些关键字段
建议：下一步应该人工查什么或执行什么
```

## 3. 第二阶段：退款排查 Agent

目标：排查 `refund_order -> WAIT_REFUND -> topic.team_refund -> Alipay refund -> CLOSE` 卡点。

重点状态：

```text
CREATE / PAY_WAIT：未支付，退单后可以直接 CLOSE
PAY_SUCCESS / MARKET：已支付，退单后应进入 WAIT_REFUND
WAIT_REFUND：等待 MQ 或支付宝退款结果
CLOSE：已关闭或退款完成
```

建议工具：

```text
query_pay_order(order_id)
query_refund_related_market_order(order_id)
query_team_refund_message(order_id)
query_alipay_refund_status(order_id)    # 后续接入，默认只读
```

排查逻辑：

```text
如果 pay_order 不存在：提示订单号错误或环境不一致
如果 status = CLOSE：说明已经完成或已经关闭
如果 status = WAIT_REFUND：继续查 topic.team_refund 是否到达商城侧
如果 MQ 到达但仍未 CLOSE：继续查支付宝退款调用是否成功
如果 MQ 未到达：检查拼团服务 refund_market_pay_order 和通知补偿
```

## 4. 第三阶段：MQ 和补偿任务排查

目标：把人工查日志、查队列、查任务表的工作交给 Agent 串起来。

关注对象：

```text
notify_task
topic.team_success
topic.team_refund
s_pay_mall_queue_2_topic_team_refund
group_buy_market_exchange
```

建议工具：

```text
query_notify_task_by_team_id(team_id)
query_notify_task_by_out_trade_no(out_trade_no)
query_rabbitmq_queue(queue_name)
query_rabbitmq_binding(exchange, routing_key)
```

输出重点：

```text
消息是否已生成
消息是否已投递
消费者是否可能没启动
任务是否可重试
是否需要人工执行补偿接口
```

## 5. 第四阶段：DCC 配置辅助

目标：让 Agent 帮忙解释和查询 DCC 配置，不默认修改配置。

只读能力：

```text
查看 downgradeSwitch
查看 cutRange
查看 rateLimiterSwitch
解释这些配置会影响哪些链路
```

有副作用动作必须人工确认：

```text
update_config?key=downgradeSwitch&value=1
update_config?key=cutRange&value=0
update_config?key=rateLimiterSwitch&value=close
```

执行前必须返回确认提示：

```text
我将调用 DCC 修改接口，这会影响线上试算/锁单链路。是否确认执行？
```

## 6. 第五阶段：项目知识问答

目标：让 Agent 读取现有讲解文档和源码，按大白话解释项目链路。

建议读取范围：

```text
讲解/全项目功能链路一本通.md
讲解/试算全链路.md
讲解/锁单全链路.md
讲解/结算全链路.md
讲解/退款全链路.md
讲解/通知补偿全链路.md
group-buy-market-*/src/main/java
s-pay-mall-ddd/*/src/main/java
```

第一版可以先做关键词搜索，不急着做向量库。

查询例子：

```text
这个订单为什么从 PAY_WAIT 到 MARKET？
TagNode 怎么判断人群？
Redis 队伍库存为什么要 incr？
退款为什么要等 topic.team_refund？
```

## 7. 安全边界

默认只读：

```text
查库只用 readonly 账号
Redis 只读
RabbitMQ 只查状态
Java API 默认只调用查询类接口
```

需要人工确认的动作：

```text
主动查支付宝交易状态
重试通知任务
发起退款
修改 DCC
补偿发送 MQ
关闭订单
```

人工确认建议使用 LangGraph human-in-the-loop 或服务层二次确认参数。

## 8. 推荐分期

第一版：

```text
FastAPI /invoke 可用
order_ops_agent 可解析 orderId
MySQL readonly 查询 pay_order
输出订单基础状态
```

第二版：

```text
接入拼团交易表
接入 notify_task
输出完整订单链路诊断
```

第三版：

```text
接入 RabbitMQ 状态
接入 Redis 状态
排查 WAIT_REFUND 和成团通知卡点
```

第四版：

```text
加入人工确认
允许安全调用主动查单、重试通知、退款接口
```

第五版：

```text
读取讲解文档和源码
做项目知识问答
接入后台页面或独立 Chat UI
```

