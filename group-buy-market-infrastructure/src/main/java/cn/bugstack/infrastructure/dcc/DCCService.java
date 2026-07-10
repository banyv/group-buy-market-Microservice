package cn.bugstack.infrastructure.dcc;



// 代码导读：这个 DCC 服务把动态配置包装成业务可读的方法，底层配置变更由扳手组件刷新。
import cn.bugstack.types.common.Constants;
import cn.bugstack.wrench.dynamic.config.center.types.annotations.DCCValue;
import lombok.Data;
import org.springframework.stereotype.Service;

import java.sql.Array;
import java.util.Arrays;
import java.util.List;

/**
 * @author Fuzhengwei bugstack.cn @小傅哥
 * @description 动态配置服务
 * @create 2025-01-03 15:38
 */
@Service
public class DCCService {

    /**
     * 降级开关 0关闭、1开启
     */
    @DCCValue("downgradeSwitch:0")
    private String downgradeSwitch = "0";

    @DCCValue("cutRange:100")
    private String cutRange = "100";

    /**
     * 黑名单名单，冒号后为默认值。
     * 这里同时也显式赋值默认值，防止注解注入失败时为 null 导致空指针异常。
     */
    @DCCValue("scBlacklist:s02c02")
    private String scBlacklist = "s02c02";

    @DCCValue("cacheSwitch:0")
    private String cacheOpenSwitch = "0";

    public boolean isDowngradeSwitch() {
        return "1".equals(downgradeSwitch);
    }

    public boolean isCutRange(String userId) {
        // 计算哈希码的绝对值
        int hashCode = Math.abs(userId.hashCode());

        // 获取最后两位
        int lastTwoDigits = hashCode % 100;

        // 判断是否在切量范围内
        if (lastTwoDigits <= Integer.parseInt(cutRange)) {
            return true;
        }

        return false;
    }

    /**
     * 判断黑名单拦截渠道，true 拦截、false 放行
     */
    public boolean isSCBlackIntercept(String source, String channel) {
        // 双重保险：虽然给了默认值，但为了健壮性，这里最好也判空
        if (null == scBlacklist) return false;

        List<String> list = Arrays.asList(scBlacklist.split(Constants.SPLIT));
        return list.contains(source + channel);
    }

    /**
     * 缓存开启开关，true为开启，1为关闭
     */
    public boolean isCacheOpenSwitch(){
        return "0".equals(cacheOpenSwitch);
    }

}
