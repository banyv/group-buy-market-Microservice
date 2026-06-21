package cn.bugstack.infrastructure.gateway.dto;

import lombok.Data;

@Data
public class RefundMarketPayOrderResponseDTO {

    private String userId;

    private String orderId;

    private String teamId;

    private String code;

    private String info;

}
