package cn.bugstack.domain.auth.service;


// 代码导读：这个认证服务负责微信登录和浏览器指纹 ticket 的领域逻辑，屏蔽底层微信接口细节。
import java.io.IOException;

public interface ILoginService {

    String createQrCodeTicket() throws Exception;

    String createQrCodeTicket(String sceneStr) throws Exception;

    String checkLogin(String ticket);

    String checkLogin(String ticket, String sceneStr);

    void saveLoginState(String ticket, String openid) throws IOException;

}
