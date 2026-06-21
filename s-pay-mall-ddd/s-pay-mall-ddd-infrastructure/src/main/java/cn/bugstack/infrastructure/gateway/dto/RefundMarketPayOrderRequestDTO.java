package cn.bugstack.infrastructure.gateway.dto;

import lombok.Data;

@Data
public class RefundMarketPayOrderRequestDTO {

    private String userId;

    private String outTradeNo;

    private String source;

    private String channel;

}
