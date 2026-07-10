package cn.bugstack.domain.trade.model.entity;


// 代码导读：这个实体对象表达领域里的业务概念，字段含义比普通 DTO 更贴近业务规则。
import cn.bugstack.domain.trade.model.valobj.NotifyConfigVO;
import cn.bugstack.domain.trade.model.valobj.NotifyTypeEnumVO;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;
import org.apache.commons.lang3.StringUtils;

import java.math.BigDecimal;

/**
 * @author Fuzhengwei bugstack.cn
 * @description 营销支付折扣实体
 * @create 2025-01-05 16:46
 */
@Data
@Builder
@AllArgsConstructor
@NoArgsConstructor
public class PayDiscountEntity {

    private static final String MQ_NOTIFY_PREFIX = "MQ:";
    private static final String DEFAULT_TEAM_SUCCESS_ROUTING_KEY = "topic.team_success";

    /** 来源 */
    private String source;
    /** 渠道 */
    private String channel;
    /** 商品ID */
    private String goodsId;
    /** 商品名称 */
    private String goodsName;
    /** 原始价格 */
    private BigDecimal originalPrice;
    /** 折扣金额 */
    private BigDecimal deductionPrice;
    /** 支付金额 */
    private BigDecimal payPrice;
    /** 外部交易单号 */
    private String outTradeNo;
    /** 通知配置 */
    private NotifyConfigVO notifyConfigVO;

    public String getNotifyUrl() {
        if (null == notifyConfigVO || null == notifyConfigVO.getNotifyType()) {
            return "";
        }

        if (NotifyTypeEnumVO.HTTP == notifyConfigVO.getNotifyType()) {
            return StringUtils.defaultString(notifyConfigVO.getNotifyUrl());
        }

        if (NotifyTypeEnumVO.MQ == notifyConfigVO.getNotifyType()) {
            return MQ_NOTIFY_PREFIX + StringUtils.defaultIfBlank(notifyConfigVO.getNotifyMQ(), DEFAULT_TEAM_SUCCESS_ROUTING_KEY);
        }

        return "";
    }
}
