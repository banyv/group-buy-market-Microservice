package cn.bugstack.domain.trade.service.refund.business.impl;


// 代码导读：这个类属于退单逆向链路，负责按订单状态和团队状态选择策略，回滚订单、通知退款并恢复库存。
import cn.bugstack.domain.trade.model.aggregate.GroupBuyRefundAggregate;
import cn.bugstack.domain.trade.model.entity.NotifyTaskEntity;
import cn.bugstack.domain.trade.model.entity.TradeRefundOrderEntity;
import cn.bugstack.domain.trade.model.valobj.TeamRefundSuccess;
import cn.bugstack.domain.trade.service.lock.factory.TradeLockRuleFilterFactory;
import cn.bugstack.domain.trade.service.refund.business.AbstractRefundOrderStrategy;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

/**
 * 未支付，未成团；发起退单（未支付），锁单量-1、组队订单状态更新
 *
 *
 *
 * 场景：用户锁单占坑了，但还没付款
数据库：子单 CREATE → CLOSE，主单 lockCount - 1
Redis：  发 MQ → 消费后 recoveryCount + 1（恢复一个坑位）


数据库操作（TradeRepository.unpaid2Refund）：
// 子单：状态 0→2
// WHERE user_id=? AND order_id=? AND status=0  ← 只有旧状态=0才更新
groupBuyOrderListDao.unpaid2Refund(orderId, userId);

// 主单：lockCount 减 1
// WHERE team_id=? AND status=0  ← 队伍还在进行中
// SET lock_count = lock_count + #{lockCount}  ← 注意是 +(-1)，等于 -1
groupBuyOrderDao.unpaid2Refund(teamId, -1);




 * @author xiaofuge bugstack.cn @小傅哥
 * 2025/7/8 07:41
 */
@Slf4j
@Service("unpaid2RefundStrategy")
public class Unpaid2RefundStrategy extends AbstractRefundOrderStrategy {


// 三个退款策略（Unpaid2Refund / Paid2Refund / PaidTeam2Refund）
// 都在 refundOrder() 方法里做了同一件事：
// 在数据库事务里写 notify_task。


// Unpaid2RefundStrategy.refundOrder():
// 1. 数据库操作 + 写 notify_task（同一事务）
// NotifyTaskEntity notifyTask = repository.unpaid2Refund(aggregate);

// // 2. 立刻异步发 MQ
// sendRefundNotifyMessage(notifyTask, "未支付，未成团");


    @Override
    public void refundOrder(TradeRefundOrderEntity tradeRefundOrderEntity) {
       // 1. 调 Repository，改数据库
        //    Aggregate 里传 -1 表示 lockCount 减 1
        log.info("退单；未支付，未成团 userId:{} teamId:{} orderId:{}", tradeRefundOrderEntity.getUserId(), tradeRefundOrderEntity.getTeamId(), tradeRefundOrderEntity.getOrderId());
        // 1. 退单；未支付，未成团
        NotifyTaskEntity notifyTaskEntity = repository.unpaid2Refund(GroupBuyRefundAggregate.buildUnpaid2RefundAggregate(tradeRefundOrderEntity, -1));

        // 2. 发送MQ消息 - 发送MQ，恢复锁单库存量使用
         // 2. 异步发 MQ，通知恢复 Redis 库存
        sendRefundNotifyMessage(notifyTaskEntity, "未支付，未成团");
    }

    @Override
    public void reverseStock(TeamRefundSuccess teamRefundSuccess) throws Exception {
        // MQ 消费后调这个方法，恢复 Redis 库存
        doReverseStock(teamRefundSuccess, "未支付，未成团，但有锁单记录，要恢复锁单库存");
    }

}
