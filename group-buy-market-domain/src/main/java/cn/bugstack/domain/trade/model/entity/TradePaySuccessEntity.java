package cn.bugstack.domain.trade.model.entity;



// 代码导读：这个实体对象表达领域里的业务概念，字段含义比普通 DTO 更贴近业务规则。
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.Date;

@Data
@Builder
@AllArgsConstructor
@NoArgsConstructor
public class TradePaySuccessEntity {

    private String source;
    private String channel;
    private String userId;
    private String outTradeNo;
    private Date outTradeTime;

}
