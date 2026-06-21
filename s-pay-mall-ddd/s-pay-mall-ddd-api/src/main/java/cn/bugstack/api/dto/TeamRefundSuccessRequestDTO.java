package cn.bugstack.api.dto;

import lombok.Data;

@Data
public class TeamRefundSuccessRequestDTO {

    private String type;

    private String userId;

    private String teamId;

    private Long activityId;

    private String orderId;

    private String outTradeNo;

}
