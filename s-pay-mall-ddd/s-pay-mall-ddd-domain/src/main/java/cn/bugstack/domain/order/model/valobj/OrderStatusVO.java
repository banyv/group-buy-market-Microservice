package cn.bugstack.domain.order.model.valobj;


// 代码导读：这个值对象用于表达状态、类型或不可拆分的业务值，让代码少用魔法字符串和裸数字。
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
