package cn.bugstack.config;



// 代码导读：这个配置属性类承接 yml 里的支付宝参数，避免支付密钥和网关地址写死在代码里。
import lombok.Data;
import org.springframework.boot.context.properties.ConfigurationProperties;


@Data
@ConfigurationProperties(prefix = "alipay",ignoreInvalidFields = true)
public class AliPayConfigProperties {
    private String app_id;

    /** 商户私钥 */
    private String merchant_private_key;

    /** 支付宝公钥 */
    private String alipay_public_key;

    /** 服务器异步通知地址 */
    private String notify_url;

    /** 页面跳转同步通知地址 */
    private String return_url;

    /** 网关地址，默认正式环境 */
    private String gatewayUrl;

    /** 签名类型，默认 RSA2 */
    private String sign_type = "RSA2";

    /** 编码，默认 UTF-8 */
    private String charset = "UTF-8";

    /** 格式，默认 json */
    private String format = "json";



}
