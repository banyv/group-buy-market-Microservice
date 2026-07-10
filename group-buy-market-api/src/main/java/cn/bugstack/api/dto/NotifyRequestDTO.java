package cn.bugstack.api.dto;


// 代码导读：这个 DTO 是接口入参或出参的快递盒，只负责承载外部请求/响应字段，不写业务规则。
import lombok.Data;

import java.util.List;

/**
 * @author Fuzhengwei bugstack.cn @小傅哥
 * @description 回调请求对象
 * @create 2025-01-31 10:08
 */
@Data
public class NotifyRequestDTO {

    /** 组队ID */
    private String teamId;
    /** 外部单号 */
    private List<String> outTradeNoList;

}
