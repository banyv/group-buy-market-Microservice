package cn.bugstack.api.dto;


// 代码导读：这个 DTO 是接口入参或出参的快递盒，只负责承载外部请求/响应字段，不写业务规则。
import lombok.Data;

@Data
public class CreatePayRequestDTO {

    // 用户ID 【实际产生中会通过登录模块获取，不需要透彻】
    private String userId;
    // 产品编号
    private String productId;
    // 拼团队伍 - 队伍ID
    private String teamId;
    // 活动ID，来自于页面调用拼团试算后，获得的活动ID信息
    private Long activityId;
    // 营销类型 - 0无营销
    private Integer marketType = 0;

}
