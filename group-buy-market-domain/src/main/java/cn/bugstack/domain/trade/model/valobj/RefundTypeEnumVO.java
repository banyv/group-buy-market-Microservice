package cn.bugstack.domain.trade.model.valobj;


// 代码导读：这个值对象用于表达状态、类型或不可拆分的业务值，让代码少用魔法字符串和裸数字。
import cn.bugstack.domain.trade.model.entity.TradeRefundOrderEntity;
import cn.bugstack.types.enums.GroupBuyOrderEnumVO;
import lombok.AllArgsConstructor;
import lombok.Getter;
import lombok.NoArgsConstructor;

import java.util.Arrays;

/**
 * 退单类型枚举
 *
 * @author xiaofuge bugstack.cn @小傅哥
 * 2025/7/11 18:59
 *
 *
 *
 * 不用枚举策略的写法：
if (teamStatus == PROGRESS && orderStatus == CREATE) {
    new Unpaid2RefundStrategy().refundOrder(...);
} else if (teamStatus == PROGRESS && orderStatus == COMPLETE) {
    new Paid2RefundStrategy().refundOrder(...);
} else if (teamStatus == COMPLETE && orderStatus == COMPLETE) {
    new PaidTeam2RefundStrategy().refundOrder(...);
} else {
    throw new RuntimeException("不支持的状态组合");
}

用枚举策略的写法：
RefundTypeEnumVO type = RefundTypeEnumVO.getRefundStrategy(teamStatus, orderStatus);
refundOrderStrategyMap.get(type.getStrategy()).refundOrder(...);

区别：
1. 枚举策略把"状态匹配"和"策略执行"分开了。
   匹配逻辑在枚举的 matches() 方法里，执行逻辑在策略实现类里。
2. 新增一种退款场景，加一个枚举值 + 新策略类即可。
   RefundOrderNodeFilter 不用改一行代码。
3. 每个枚举值自带中文描述，打日志时直接 type.getInfo() 即可。

 *
 *
 *
 *
 */
@Getter
@AllArgsConstructor
@NoArgsConstructor
public enum RefundTypeEnumVO {

    UNPAID_UNLOCK("unpaid_unlock", "unpaid2RefundStrategy", "未支付，未成团") {
        @Override
        public boolean matches(GroupBuyOrderEnumVO groupBuyOrderEnumVO, TradeOrderStatusEnumVO tradeOrderStatusEnumVO) {
           // 队伍进行中（还没成团）+ 订单未支付
            return GroupBuyOrderEnumVO.PROGRESS.equals(groupBuyOrderEnumVO) && TradeOrderStatusEnumVO.CREATE.equals(tradeOrderStatusEnumVO);
        }
    },

    PAID_UNFORMED("paid_unformed", "paid2RefundStrategy", "已支付，未成团") {
        @Override
        public boolean matches(GroupBuyOrderEnumVO groupBuyOrderEnumVO, TradeOrderStatusEnumVO tradeOrderStatusEnumVO) {
            // 队伍进行中 + 订单已支付
            return GroupBuyOrderEnumVO.PROGRESS.equals(groupBuyOrderEnumVO) && TradeOrderStatusEnumVO.COMPLETE.equals(tradeOrderStatusEnumVO);
        }
    },

    PAID_FORMED("paid_formed", "paidTeam2RefundStrategy", "已支付，已成团") {
        @Override
        public boolean matches(GroupBuyOrderEnumVO groupBuyOrderEnumVO, TradeOrderStatusEnumVO tradeOrderStatusEnumVO) {
            // 完成、完成含退单，都做此处理
            // 队伍已完成或含退单 + 订单已支付
            return (GroupBuyOrderEnumVO.COMPLETE.equals(groupBuyOrderEnumVO) || GroupBuyOrderEnumVO.COMPLETE_FAIL.equals(groupBuyOrderEnumVO))
                    && TradeOrderStatusEnumVO.COMPLETE.equals(tradeOrderStatusEnumVO);
        }
    },
    ;

    private String code;
    private String strategy;
    private String info;

    /**
     * 抽象方法，由每个枚举值实现自己的匹配逻辑
     */
    public abstract boolean matches(GroupBuyOrderEnumVO groupBuyOrderEnumVO, TradeOrderStatusEnumVO tradeOrderStatusEnumVO);

    /**
     * 根据状态组合获取对应的退款策略枚举
     * // 遍历所有枚举值，找到第一个匹配的
     */
    public static RefundTypeEnumVO getRefundStrategy(GroupBuyOrderEnumVO groupBuyOrderEnumVO, TradeOrderStatusEnumVO tradeOrderStatusEnumVO) {
        return Arrays.stream(values())
                .filter(refundType -> refundType.matches(groupBuyOrderEnumVO, tradeOrderStatusEnumVO))
                .findFirst()
                .orElseThrow(() -> new RuntimeException("不支持的退款状态组合: groupBuyOrderStatus=" + groupBuyOrderEnumVO + ", tradeOrderStatus=" + tradeOrderStatusEnumVO));
    }

    public static RefundTypeEnumVO getRefundTypeEnumVOByCode(String code) {
        switch (code) {
            case "unpaid_unlock":
                return UNPAID_UNLOCK;
            case "paid_unformed":
                return PAID_UNFORMED;
            case "paid_formed":
                return PAID_FORMED;
        }
        throw new RuntimeException("退单类型枚举值不存在: " + code);
    }

}
