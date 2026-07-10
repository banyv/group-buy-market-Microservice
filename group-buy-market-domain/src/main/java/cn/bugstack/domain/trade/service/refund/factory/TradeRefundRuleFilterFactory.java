package cn.bugstack.domain.trade.service.refund.factory;


// 代码导读：这个类属于退单逆向链路，负责按订单状态和团队状态选择策略，回滚订单、通知退款并恢复库存。
import cn.bugstack.domain.trade.model.entity.*;
import cn.bugstack.domain.trade.service.lock.factory.TradeLockRuleFilterFactory;
import cn.bugstack.domain.trade.service.lock.filter.ActivityUsabilityRuleFilter;
import cn.bugstack.domain.trade.service.lock.filter.TeamStockOccupyRuleFilter;
import cn.bugstack.domain.trade.service.lock.filter.UserTakeLimitRuleFilter;
import cn.bugstack.domain.trade.service.refund.filter.DataNodeFilter;
import cn.bugstack.domain.trade.service.refund.filter.RefundOrderNodeFilter;
import cn.bugstack.domain.trade.service.refund.filter.UniqueRefundNodeFilter;
import cn.bugstack.wrench.design.framework.link.model2.LinkArmory;
import cn.bugstack.wrench.design.framework.link.model2.chain.BusinessLinkedList;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.context.annotation.Bean;
import org.springframework.stereotype.Service;

/**
 * 交易退单工程
 *
 * @author xiaofuge bugstack.cn @小傅哥
 * 2025/7/30 09:58
 *
 * 退款责任链和锁单/结算责任链的上下文传递对比

锁单链的 context：放"活动信息"、"用户参与次数"
结算链的 context：放"锁单信息"、"队伍信息"
退款链的 context：放"订单信息"、"队伍信息"

三条链的 DynamicContext 结构不同，但思想完全一样——
每个 Filter 往里放东西，后面的 Filter 拿出来用。
 *
 */
@Slf4j
@Service
public class TradeRefundRuleFilterFactory {

// 顺序是：
// DataNodeFilter
// -> UniqueRefundNodeFilter
// -> RefundOrderNodeFilter

    @Bean("tradeRefundRuleFilter")
    public BusinessLinkedList<TradeRefundCommandEntity, DynamicContext, TradeRefundBehaviorEntity> tradeRefundRuleFilter(
            DataNodeFilter dataNodeFilter,
            UniqueRefundNodeFilter uniqueRefundNodeFilter,
            RefundOrderNodeFilter refundOrderNodeFilter) {

        // 组装链
        LinkArmory<TradeRefundCommandEntity, DynamicContext, TradeRefundBehaviorEntity> linkArmory =
                new LinkArmory<>("退单规则过滤链",
                        dataNodeFilter,
                        uniqueRefundNodeFilter,
                        refundOrderNodeFilter);

        // 链对象
        return linkArmory.getLogicLink();
    }


// DynamicContext 在 [TradeRefundRuleFilterFactory.java里面放两份数据：
// marketPayOrderEntity：用户订单信息
// groupBuyTeamEntity：团队信息

    @Data
    @Builder
    @AllArgsConstructor
    @NoArgsConstructor
    public static class DynamicContext {

        private MarketPayOrderEntity marketPayOrderEntity;

        private GroupBuyTeamEntity groupBuyTeamEntity;

    }

}
