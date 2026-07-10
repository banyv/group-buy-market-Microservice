package cn.bugstack.domain.trade.model.entity;


// 代码导读：这个实体对象表达领域里的业务概念，字段含义比普通 DTO 更贴近业务规则。
import cn.bugstack.domain.trade.model.valobj.RefundTypeEnumVO;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 退单实体对象
 *
 * @author xiaofuge bugstack.cn @小傅哥
 * 2025/7/8 08:03
 */
@Data
@Builder
@AllArgsConstructor
@NoArgsConstructor
public class TradeRefundCommandEntity {

    /**
     * 用户ID
     */
    private String userId;

    /**
     * 外部交易单号
     */
    private String outTradeNo;

    /** 渠道 */
    private String source;

    /** 来源 */
    private String channel;

}
