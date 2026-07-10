package cn.bugstack.domain.activity.model.valobj;


// 代码导读：这个值对象用于表达状态、类型或不可拆分的业务值，让代码少用魔法字符串和裸数字。
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;

import java.math.BigDecimal;

/**
 * @author Fuzhengwei bugstack.cn @小傅哥
 * @description 商品信息
 * @create 2024-12-21 10:45
 */
@Getter
@Builder
@AllArgsConstructor
@NoArgsConstructor
public class SkuVO {

    /** 商品ID */
    private String goodsId;
    /** 商品名称 */
    private String goodsName;
    /** 原始价格 */
    private BigDecimal originalPrice;

}
