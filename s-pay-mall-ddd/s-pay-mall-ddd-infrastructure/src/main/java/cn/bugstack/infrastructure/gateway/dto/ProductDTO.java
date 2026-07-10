package cn.bugstack.infrastructure.gateway.dto;



// 代码导读：这个网关 DTO 用来承载调用外部服务时的请求或响应字段，是服务间通信的参数盒子。
import lombok.Data;

import java.math.BigDecimal;

@Data
public class ProductDTO {
    private String productId;
    private String productName;
    private String productDesc;
    private BigDecimal price;



}
