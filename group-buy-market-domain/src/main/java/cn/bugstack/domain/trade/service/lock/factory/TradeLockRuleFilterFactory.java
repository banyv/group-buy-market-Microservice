package cn.bugstack.domain.trade.service.lock.factory;


import cn.bugstack.domain.trade.model.entity.GroupBuyActivityEntity;
import cn.bugstack.domain.trade.model.entity.TradeLockRuleCommandEntity;
import cn.bugstack.domain.trade.model.entity.TradeLockRuleFilterBackEntity;
import cn.bugstack.domain.trade.service.lock.TradeLockOrderService;
import cn.bugstack.domain.trade.service.lock.filter.ActivityUsabilityRuleFilter;
import cn.bugstack.domain.trade.service.lock.filter.UserTakeLimitRuleFilter;

import cn.bugstack.types.design.framework.link.model2.LinkArmory;
import cn.bugstack.types.design.framework.link.model2.chain.BusinessLinkedList;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;
import lombok.extern.slf4j.Slf4j;

import javax.swing.Spring;

import org.springframework.context.annotation.Bean;
import org.springframework.stereotype.Service;

@Slf4j
@Service
public class TradeLockRuleFilterFactory {




// 从 TradeLockOrderService.lockMarketPayOrder() “跳到/走到” ActivityUsabilityRuleFilter 的路径，本质是： Trade 里调用一个“责任链容器” tradeRuleFilter ，容器内部按装配顺序执行第一个 Filter 。按代码位置我给你把“怎么连起来”的关键点串一遍：

// 1）Trade 里触发责任链 在你选的这段里：
//  TradeLockOrderService.lockMarketPayOrder

// 核心就是这一句：

// - tradeRuleFilter.apply(TradeLockRuleCommandEntity..., new TradeLockRuleFilterFactory.DynamicContext())
// 这里的 tradeRuleFilter 类型是：

// - BusinessLinkedList<TradeLockRuleCommandEntity, TradeLockRuleFilterFactory.DynamicContext, TradeLockRuleFilterBackEntity>
// 它是 Spring 注入的一个 Bean（不是你在 TradeLockOrderService 里 new 出来的）。

// 2）这个责任链容器（tradeRuleFilter）是在哪里装起来的？ 在工厂里：
//  TradeLockRuleFilterFactory.tradeRuleFilter

// 关键是这一行：

// - new LinkArmory<>("交易规则过滤链", activityUsabilityRuleFilter, userTakeLimitRuleFilter);
// 这里参数的顺序就是执行顺序 ，所以：

// - 第一个节点 = activityUsabilityRuleFilter
// - 第二个节点 = userTakeLimitRuleFilter

    @Bean("tradeRuleFilter")
    public BusinessLinkedList<TradeLockRuleCommandEntity, TradeLockRuleFilterFactory.DynamicContext, TradeLockRuleFilterBackEntity> tradeRuleFilter(ActivityUsabilityRuleFilter activityUsabilityRuleFilter , UserTakeLimitRuleFilter userTakeLimitRuleFilter){

        LinkArmory<TradeLockRuleCommandEntity, TradeLockRuleFilterFactory.DynamicContext, TradeLockRuleFilterBackEntity> linkArmory =
                new LinkArmory<>("交易规则过滤链",activityUsabilityRuleFilter,userTakeLimitRuleFilter);

        // 链对象
        return linkArmory.getLogicLink();


    }


    @Data
    @Builder
    @AllArgsConstructor
    @NoArgsConstructor
    public static  class DynamicContext{
        public GroupBuyActivityEntity groupBuyActivity;


    }


}
