package cn.bugstack.domain.auth.adapter.port;


// 代码导读：这个端口接口定义领域层访问外部系统的能力，把业务规则和外部调用细节隔开。
import java.io.IOException;

public interface ILoginPort {

    String createQrCodeTicket() throws IOException;

    String createQrCodeTicket(String sceneStr) throws IOException;

    void sendLoginTemplate(String openid) throws IOException;

}
