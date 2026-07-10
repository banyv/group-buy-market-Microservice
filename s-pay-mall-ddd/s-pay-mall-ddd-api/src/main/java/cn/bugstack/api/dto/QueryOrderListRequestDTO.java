package cn.bugstack.api.dto;


// 代码导读：这个 DTO 是接口入参或出参的快递盒，只负责承载外部请求/响应字段，不写业务规则。
import lombok.Data;

@Data
public class QueryOrderListRequestDTO {

    /** 用户ID */
    private String userId;
    /** 分页参数：大于此ID的记录 */
    private Long lastId;
    /** 每页数量 */
    private Integer pageSize = 10;

}