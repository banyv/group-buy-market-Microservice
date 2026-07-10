package cn.bugstack.domain.trade.service.lock.filter;


// 代码导读：这个类属于锁单链路，负责在支付前校验活动、限制参与次数、抢占队伍坑位并落库占坑。
import cn.bugstack.domain.trade.adapter.repository.ITradeRepository;
import cn.bugstack.domain.trade.model.entity.GroupBuyActivityEntity;
import cn.bugstack.domain.trade.model.entity.TradeLockRuleCommandEntity;
import cn.bugstack.domain.trade.model.entity.TradeLockRuleFilterBackEntity;
import cn.bugstack.domain.trade.service.lock.factory.TradeLockRuleFilterFactory;

import cn.bugstack.types.enums.ResponseCode;
import cn.bugstack.types.exception.AppException;
import cn.bugstack.wrench.design.framework.link.model2.handler.ILogicHandler;
import lombok.extern.slf4j.Slf4j;
import org.apache.commons.lang3.StringUtils;
import org.springframework.stereotype.Service;

import javax.annotation.Resource;

/**
 * @author Fuzhengwei bugstack.cn @小傅哥
 * @description 组队库存占用规则过滤
 * @create 2025-04-05 09:41
 * Filter 3：TeamStockOccupyRuleFilter —— "这个队伍还有坑吗？（Redis 抢坑）"
 */


// 核心逻辑：
// 1. 如果 teamId 为空（新开团），直接放行
// 2. 如果 teamId 不为空（参老团），生成 Redis key
// 3. 调 repository.occupyTeamStock(teamStockKey, recoveryKey, target, validTime)
//    → redisService.incr(teamStockKey) + 1  // 原子自增拿号码牌
//    → 如果 号码 > target + recoveryCount → 抛 E0008：坑满了
//    → 通过则 setNx 兜底锁
// 4. 把 recoveryKey 放进返回对象（万一后面失败，要靠它恢复库存）





// 这一层干了什么： 三个 Filter 共用同一个 DynamicContext，
// 第 1 关放进去的数据（活动信息），第 2 关和第 3 关直接用。
// 这是一种上下文传递模式。

// 这一层的规则： 返回 null = 通过，抛异常 = 中断。
// 节点不需要知道谁是下一个——Factory 已经排好序了。





@Slf4j
@Service
public class TeamStockOccupyRuleFilter implements ILogicHandler<TradeLockRuleCommandEntity, TradeLockRuleFilterFactory.DynamicContext, TradeLockRuleFilterBackEntity> {

    @Resource
    private ITradeRepository repository;

    @Override
    public TradeLockRuleFilterBackEntity apply(TradeLockRuleCommandEntity requestParameter, TradeLockRuleFilterFactory.DynamicContext dynamicContext) throws Exception {
        log.info("交易规则过滤-组队库存校验{} activityId:{}", requestParameter.getUserId(), requestParameter.getActivityId());

        // 1. teamId 为空，则为首次开团，不做拼团组队目标量库存限制
        String teamId = requestParameter.getTeamId();
        if (StringUtils.isBlank(teamId)) {
            return TradeLockRuleFilterBackEntity.builder()
                    .userTakeOrderCount(dynamicContext.getUserTakeOrderCount())
                    .build();
        }

        // 2. 抢占库存；通过抢占 Redis 缓存库存，来降低对数据库的操作压力。
        GroupBuyActivityEntity groupBuyActivity = dynamicContext.getGroupBuyActivity();
        Integer target = groupBuyActivity.getTarget();
        Integer validTime = groupBuyActivity.getValidTime();
        String teamStockKey = dynamicContext.generateTeamStockKey(teamId);
        String recoveryTeamStockKey = dynamicContext.generateRecoveryTeamStockKey(teamId);

        boolean status = repository.occupyTeamStock(teamStockKey, recoveryTeamStockKey, target, validTime);

        if (!status) {
            log.warn("交易规则过滤-组队库存校验{} activityId:{} 抢占失败:{}", requestParameter.getUserId(), requestParameter.getActivityId(), teamStockKey);
            throw new AppException(ResponseCode.E0008);
        }

        return TradeLockRuleFilterBackEntity.builder()
                .userTakeOrderCount(dynamicContext.getUserTakeOrderCount())
                .recoveryTeamStockKey(recoveryTeamStockKey)
                .build();
    }

}
