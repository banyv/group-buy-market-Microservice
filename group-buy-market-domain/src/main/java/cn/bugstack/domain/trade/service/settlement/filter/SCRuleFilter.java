package cn.bugstack.domain.trade.service.settlement.filter;



// 代码导读：这个类属于结算链路，负责在支付成功后把占坑订单推进为成交，并在成团时触发通知。
import cn.bugstack.domain.trade.adapter.repository.ITradeRepository;
import cn.bugstack.domain.trade.model.entity.TradeSettlementRuleFilterBackEntity;
import cn.bugstack.domain.trade.model.entity.TradeSettlementRuleCommandEntity;
import cn.bugstack.domain.trade.service.settlement.factory.TradeSettlementRuleFilterFactory;

import cn.bugstack.types.enums.ResponseCode;
import cn.bugstack.types.exception.AppException;
import cn.bugstack.wrench.design.framework.link.model2.handler.ILogicHandler;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import javax.annotation.Resource;


// SCRuleFilter —— 渠道黑名单




@Slf4j
@Service
public class SCRuleFilter implements ILogicHandler<TradeSettlementRuleCommandEntity, TradeSettlementRuleFilterFactory.DynamicContext, TradeSettlementRuleFilterBackEntity> {
    @Resource
    private ITradeRepository repository;

    @Override
    public TradeSettlementRuleFilterBackEntity apply(TradeSettlementRuleCommandEntity requestParameter, TradeSettlementRuleFilterFactory.DynamicContext dynamicContext) throws Exception {
        log.info("结算规则过滤-渠道黑名单校验{} outTradeNo:{}", requestParameter.getUserId(), requestParameter.getOutTradeNo());



        // 调 DCC 动态配置：查 source+channel 是否在黑名单里
        boolean intercept = repository.isSCBlackIntercept(requestParameter.getSource(), requestParameter.getChannel());


        // DCCService 里把 scBlacklist 按逗号拆开：
        // "s02c02,s03c03" → 包含 "s01c01" 吗？不包含 → 放行
       // 如果黑名单是 "s01c01,s02c02" → 包含 → 拦截！
        if (intercept){
            throw new AppException(ResponseCode.E0105);
        }

        return  next(requestParameter,dynamicContext);


    }
}
