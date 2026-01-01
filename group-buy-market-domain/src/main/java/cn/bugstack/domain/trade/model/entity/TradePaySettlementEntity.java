package cn.bugstack.domain.trade.model.entity;


import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

@Data
@Builder
@AllArgsConstructor
@NoArgsConstructor
public class TradePaySettlementEntity {

    //渠道
    public String source;
    //来源
    public String channel;
    //用户ID
    public String userId;
    //拼单组队ID
    public String teamId;
    //活动ID
    public Long activityId;
    //外部交易单号
    public String outTradeNo;




}
