package cn.bugstack.api.dto;


// 代码导读：这个 DTO 是接口入参或出参的快递盒，只负责承载外部请求/响应字段，不写业务规则。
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
