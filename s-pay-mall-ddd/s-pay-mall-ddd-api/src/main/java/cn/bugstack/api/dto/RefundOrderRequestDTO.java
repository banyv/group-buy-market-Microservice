package cn.bugstack.api.dto;


// 代码导读：这个 DTO 是接口入参或出参的快递盒，只负责承载外部请求/响应字段，不写业务规则。
import lombok.Data;

/**
 * 退单请求DTO
 */
@Data
public class RefundOrderRequestDTO {

    /** 用户ID */
    private String userId;

    /** 订单号 */
    private String orderId;

}