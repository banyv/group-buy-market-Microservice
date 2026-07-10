package cn.bugstack.api.dto;


// 代码导读：这个 DTO 是接口入参或出参的快递盒，只负责承载外部请求/响应字段，不写业务规则。
import lombok.Data;

/**
 * 退单响应DTO
 */
@Data
public class RefundOrderResponseDTO {

    /** 退单是否成功 */
    private Boolean success;

    /** 退单消息 */
    private String message;

    /** 订单号 */
    private String orderId;

}