package cn.bugstack.test.types;


// 代码导读：这个测试类用来验证项目里的某段业务链路，重点看测试方法准备了什么数据、调用了哪个服务、最后断言什么结果。
import cn.bugstack.test.types.rule01.factory.Rule01TradeRuleFactory;
import cn.bugstack.test.types.rule02.factory.Rule02TradeRuleFactory;

import cn.bugstack.wrench.design.framework.link.model1.ILogicLink;
import com.alibaba.fastjson.JSON;
import lombok.extern.slf4j.Slf4j;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.redisson.api.RTopic;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.test.context.junit4.SpringRunner;

import javax.annotation.Resource;

@Slf4j
@RunWith(SpringRunner.class)
@SpringBootTest
public class Link01Test {

    @Resource
    public Rule01TradeRuleFactory rule01TradeRuleFactory;

    @MockBean
    private RTopic rTopic;  // 模拟 Redisson Topic




    @Test
    public void test_model01_01() throws Exception {
        ILogicLink<String, Rule02TradeRuleFactory.DynamicContext, String> logicLink = rule01TradeRuleFactory.openLogicLink();
        String logic = logicLink.apply("123", new Rule02TradeRuleFactory.DynamicContext());
        log.info("测试结果:{}", JSON.toJSONString(logic));
    }

}
