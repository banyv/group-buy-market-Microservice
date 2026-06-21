package cn.bugstack.domain.order.model.valobj;

import lombok.AllArgsConstructor;
import lombok.Getter;

@Getter
@AllArgsConstructor
public enum OrderStatusVO {

    CREATE("CREATE", "create"),
    PAY_WAIT("PAY_WAIT", "pay wait"),
    PAY_SUCCESS("PAY_SUCCESS", "pay success"),
    DEAL_DONE("DEAL_DONE", "deal done"),
    CLOSE("CLOSE", "close"),
    MARKET("MARKET", "market settlement"),
    WAIT_REFUND("WAIT_REFUND", "wait refund"),
    ;

    private final String code;
    private final String desc;

}
