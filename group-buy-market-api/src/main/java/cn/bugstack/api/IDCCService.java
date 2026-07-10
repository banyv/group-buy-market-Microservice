package cn.bugstack.api;


// 代码导读：这个 API 接口定义对外暴露的能力，Controller 按它实现，调用方按它传参。
import cn.bugstack.api.response.Response;

/**
 * @author Fuzhengwei bugstack.cn @小傅哥
 * @description DCC 动态配置中心
 * @create 2025-01-03 19:16
 */
public interface IDCCService {

    Response<Boolean> updateConfig(String key, String value);

}
