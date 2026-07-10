package cn.bugstack.config;


// 代码导读：这个配置类创建 OkHttpClient，成团后发 HTTP 回调通知外部系统时会用到。
import okhttp3.OkHttpClient;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * @author Fuzhengwei bugstack.cn @小傅哥
 * @description http 框架
 * @create 2025-01-31 09:13
 */
@Configuration
public class OKHttpClientConfig {

    @Bean
    public OkHttpClient httpClient() {
        return new OkHttpClient();
    }

}
