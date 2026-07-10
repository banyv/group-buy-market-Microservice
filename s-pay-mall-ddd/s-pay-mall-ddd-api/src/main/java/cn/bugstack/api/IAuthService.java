package cn.bugstack.api;


// 代码导读：这个 API 接口定义对外暴露的能力，Controller 按它实现，调用方按它传参。
import cn.bugstack.api.response.Response;

public interface IAuthService {

    Response<String> weixinQrCodeTicket();

    Response<String> weixinQrCodeTicket(String sceneStr);

    Response<String> checkLogin(String ticket);

    Response<String> checkLogin(String ticket, String sceneStr);

}
