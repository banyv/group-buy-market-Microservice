package cn.bugstack.domain.activity.model.valobj;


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
