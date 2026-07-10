package cn.bugstack.domain.trade.service.refund.business;


// 代码导读：这个类属于退单逆向链路，负责按订单状态和团队状态选择策略，回滚订单、通知退款并恢复库存。
import cn.bugstack.domain.trade.adapter.repository.ITradeRepository;
import cn.bugstack.domain.trade.model.entity.NotifyTaskEntity;
import cn.bugstack.domain.trade.model.valobj.TeamRefundSuccess;
import cn.bugstack.domain.trade.service.ITradeTaskService;
import cn.bugstack.domain.trade.service.lock.factory.TradeLockRuleFilterFactory;
import cn.bugstack.types.exception.AppException;
import com.alibaba.fastjson.JSON;
import lombok.extern.slf4j.Slf4j;

import javax.annotation.Resource;
import java.util.Map;
import java.util.concurrent.ThreadPoolExecutor;

/**
 * 退单策略抽象基类
 * 提供共用的依赖注入和MQ消息发送功能
 *MQ 恢复 Redis 库存 —— 为什么要通过 MQ？
 第 2.2 层：异步发 MQ
 * @author xiaofuge bugstack.cn @小傅哥
 * @create 2025-01-01 00:00
 */
@Slf4j
public abstract class AbstractRefundOrderStrategy implements IRefundOrderStrategy {

    @Resource
    protected ITradeRepository repository;

    @Resource
    protected ITradeTaskService tradeTaskService;

    @Resource
    protected ThreadPoolExecutor threadPoolExecutor;

    /**
     * 异步发送MQ消息
     * @param notifyTaskEntity 通知任务实体
     * @param refundType 退单类型描述
     */

// 这里和链路A（拼团成功通知）调的是同一个 execNotifyJob 方法。
// 统一的执行入口。

// 为什么要通过 MQ 而不是直接改 Redis？

// 延伸知识点：MQ 隔离数据库事务和 Redis 操作

// 数据库操作在 @Transactional 事务里，Redis 操作不在事务里。
// 如果数据库回滚了，Redis 已经改了，数据就不一致了。

// 通过 MQ 的话：
// 1. notify_task 是和数据库操作在同一个事务里写的        ← DB 事务保证
// 2. 事务提交后，异步发 MQ                            ← 成功则消费，失败则重试
// 3. MQ 消费后才恢复 Redis 库存                       ← 解耦
// 4. 如果 MQ 消费失败，notify_task 还在，定时任务会补偿重发  ← 兜底
// 5. 如果 MQ 重复消费，setNx 幂等锁保证不会重复恢复       ← 防重

// 这就是"本地消息表 + MQ 最终一致性"——数据库先稳住，Redis 慢慢恢复。


    protected void sendRefundNotifyMessage(NotifyTaskEntity notifyTaskEntity, String refundType) {
        if (null != notifyTaskEntity) {
            // 线程池异步执行，不阻塞退款请求
            threadPoolExecutor.execute(() -> {
                Map<String, Integer> notifyResultMap = null;
                try {
                    // ★ 这里调的是同一条 execNotifyJob 路径！
                    notifyResultMap = tradeTaskService.execNotifyJob(notifyTaskEntity);
                    log.info("回调通知交易退单({}) result:{}", refundType, JSON.toJSONString(notifyResultMap));
                } catch (Exception e) {
                    log.error("回调通知交易退单失败({}) result:{}", refundType, JSON.toJSONString(notifyResultMap), e);
                    throw new AppException(e.getMessage());
                }
            });
        }
    }

    /**
     * 通用库存恢复逻辑
     * @param teamRefundSuccess 团队退单成功信息
     * @param refundType 退单类型描述
     * @throws Exception 异常
     */
    protected void doReverseStock(TeamRefundSuccess teamRefundSuccess, String refundType) throws Exception {
        log.info("退单；恢复锁单量 - {} {} {} {}", refundType, teamRefundSuccess.getUserId(), teamRefundSuccess.getActivityId(), teamRefundSuccess.getTeamId());
        // 1. 恢复库存key
        // 1. 生成 recovery key
        String recoveryTeamStockKey = TradeLockRuleFilterFactory.generateRecoveryTeamStockKey(teamRefundSuccess.getActivityId(), teamRefundSuccess.getTeamId());
        // 2. 退单恢复库存
        // 2. 调 Repository，内部有 setNx 幂等锁
        repository.refund2AddRecovery(recoveryTeamStockKey, teamRefundSuccess.getOrderId());
    }

}