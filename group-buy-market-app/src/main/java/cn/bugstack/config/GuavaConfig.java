package cn.bugstack.config;


// 代码导读：这个配置类创建本地 Guava Cache，用来放短生命周期的试算或临时数据。
import com.google.common.cache.Cache;
import com.google.common.cache.CacheBuilder;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import java.util.concurrent.TimeUnit;

@Configuration
public class GuavaConfig {

    // 名字叫 cache，注入时用 @Resource(name = "cache") 可以明确拿到这个本地缓存。
    @Bean(name = "cache")
    public Cache<String, String> cache() {
        return CacheBuilder.newBuilder()
                .expireAfterWrite(3, TimeUnit.SECONDS)
                .build();
    }

}
