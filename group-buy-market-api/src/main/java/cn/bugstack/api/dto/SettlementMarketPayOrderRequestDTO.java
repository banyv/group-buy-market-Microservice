package cn.bugstack.api.dto;



// 代码导读：这个 DTO 是接口入参或出参的快递盒，只负责承载外部请求/响应字段，不写业务规则。
import lombok.Data;

import java.util.Date;

@Data
public class SettlementMarketPayOrderRequestDTO {


// 1. 参数校验
    private String source;
    private String channel;
    private String userId;
    private String outTradeNo;
    private Date outTradeTime;

}
