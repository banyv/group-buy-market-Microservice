package cn.bugstack.domain.activity.model.valobj;



// 代码导读：这个值对象用于表达状态、类型或不可拆分的业务值，让代码少用魔法字符串和裸数字。
import lombok.AllArgsConstructor;
import lombok.Getter;
import lombok.NoArgsConstructor;

@Getter
@AllArgsConstructor
@NoArgsConstructor
public enum DiscountTypeEnum {

    Base(0, "基础折扣"),
    TAG(1,"人群标签"),
    ;

    private Integer code;
    private String desc;

    public static DiscountTypeEnum get(Integer code){
        switch (code){
            case  0:
                return Base;
            case  1:
                return TAG;
            default:
                throw new RuntimeException("未知的折扣类型");


        }
    }


}
