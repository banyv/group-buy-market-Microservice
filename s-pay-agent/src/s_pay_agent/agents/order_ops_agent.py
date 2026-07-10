from s_pay_agent.schema import ChatMessage, UserInput


class OrderOpsAgent:
    """Placeholder agent for future group-buying operations diagnostics."""

    key = "order_ops_agent"
    description = "拼团交易智能运维助手占位 Agent，用于后续排查订单、退款、MQ、补偿任务。"

    async def invoke(self, user_input: UserInput) -> ChatMessage:
        message = (
            "当前是 S Pay Agent 骨架占位响应，暂时不会调用 Java 接口、数据库、Redis 或 RabbitMQ。\n\n"
            "后续 order_ops_agent 会按这个方向实现：\n"
            "1. 根据 userId/orderId/outTradeNo 查询商城订单 pay_order。\n"
            "2. 查询拼团交易、队伍、成团和 notify_task 状态。\n"
            "3. 检查退款状态、WAIT_REFUND、topic.team_refund 和补偿任务。\n"
            "4. 给出卡点原因和下一步建议。\n"
            "5. 对主动查单、重试通知、发起退款等副作用动作先要求人工确认。"
        )
        return ChatMessage(type="ai", content=message)


order_ops_agent = OrderOpsAgent()

