package cn.bugstack.infrastructure.gateway.dto;


// 代码导读：这个网关 DTO 用来承载调用外部服务时的请求或响应字段，是服务间通信的参数盒子。
import lombok.Data;

/**
 * @author Fuzhengwei bugstack.cn @小傅哥
 * @description 获取 Access token DTO 对象
 * @create 2024-02-25 09:21
 */
@Data
public class WeixinTokenResponseDTO {

    private String access_token;
    private int expires_in;
    private String errcode;
    private String errmsg;

}
