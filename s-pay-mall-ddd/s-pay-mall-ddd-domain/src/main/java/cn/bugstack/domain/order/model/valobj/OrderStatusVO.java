package cn.bugstack.domain.order.model.valobj;

import lombok.AllArgsConstructor;
import lombok.Getter;

@Getter
@AllArgsConstructor
public enum OrderStatusVO {

    CREATE("CREATE", "创建完成"),
    PAY_WAIT("PAY_WAIT", "等待支付"),
    PAY_SUCCESS("PAY_SUCCESS", "支付成功"),
    DEAL_DONE("DEAL_DONE", "交易完成"),
    CLOSE("CLOSE", "订单关闭"),
    MARKET("MARKET", "营销结算"),
    ;

    private final String code;
    private final String desc;

}
