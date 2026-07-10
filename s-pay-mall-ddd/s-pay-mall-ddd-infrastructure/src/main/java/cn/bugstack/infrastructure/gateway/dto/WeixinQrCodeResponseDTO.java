package cn.bugstack.infrastructure.gateway.dto;


// 代码导读：这个网关 DTO 用来承载调用外部服务时的请求或响应字段，是服务间通信的参数盒子。
import lombok.Data;

/**
 * @author Fuzhengwei bugstack.cn @小傅哥
 * @description 获取微信登录二维码响应对象
 * @create 2024-02-25 09:36
 */
@Data
public class WeixinQrCodeResponseDTO {

    private String ticket;
    private Long expire_seconds;
    private String url;

}
