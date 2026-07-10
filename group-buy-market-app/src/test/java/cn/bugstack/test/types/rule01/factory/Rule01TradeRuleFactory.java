package cn.bugstack.test.types.rule01.factory;


// 代码导读：这个测试类用来验证项目里的某段业务链路，重点看测试方法准备了什么数据、调用了哪个服务、最后断言什么结果。
import cn.bugstack.test.types.rule01.logic.RuleLogic101;
import cn.bugstack.test.types.rule01.logic.RuleLogic102;
import cn.bugstack.test.types.rule02.factory.Rule02TradeRuleFactory;

import cn.bugstack.wrench.design.framework.link.model1.ILogicLink;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;
import org.springframework.stereotype.Service;

import javax.annotation.Resource;

@Service
public class Rule01TradeRuleFactory {

    @Resource
    private RuleLogic101 ruleLogic101;
    @Resource
    private RuleLogic102 ruleLogic102;

    public ILogicLink<String, Rule02TradeRuleFactory.DynamicContext, String> openLogicLink() {
        ruleLogic101.appendNext(ruleLogic102);
        return ruleLogic101;
    }

    @Data
    @Builder
    @AllArgsConstructor
    @NoArgsConstructor
    public static class DynamicContext {
        private String age;
    }

}
