package cn.bugstack.infrastructure.adapter.port;

import cn.bugstack.domain.trade.adapter.port.ITradePort;
import cn.bugstack.domain.trade.model.entity.NotifyTaskEntity;
import cn.bugstack.infrastructure.event.EventPublisher;
import cn.bugstack.infrastructure.gateway.GroupBuyNotifyService;
import cn.bugstack.infrastructure.redis.IRedisService;
import cn.bugstack.types.enums.NotifyTaskHTTPEnumVO;
import lombok.extern.slf4j.Slf4j;
import org.apache.commons.lang3.StringUtils;
import org.redisson.api.RLock;
import org.springframework.stereotype.Service;

import javax.annotation.Resource;
import java.util.concurrent.TimeUnit;

@Slf4j
@Service
public class TradePort implements ITradePort {

    private static final String MQ_NOTIFY_PREFIX = "MQ:";
    private static final String DEFAULT_TEAM_SUCCESS_ROUTING_KEY = "topic.team_success";

    @Resource
    private GroupBuyNotifyService groupBuyNotifyService;

    @Resource
    private EventPublisher eventPublisher;

    @Resource
    private IRedisService redisService;

    @Override
    public String groupBuyNotify(NotifyTaskEntity notifyTaskEntity) throws Exception {
        RLock lock = redisService.getLock(notifyTaskEntity.lockKey());
        try {
            if (lock.tryLock(3, 0, TimeUnit.SECONDS)) {
                try {
                    String notifyTarget = notifyTaskEntity.getNotifyUrl();
                    if (StringUtils.isBlank(notifyTarget) || "NONE".equalsIgnoreCase(notifyTarget)) {
                        log.warn("拼团回调通知目标为空，跳过通知 teamId:{} payload:{}", notifyTaskEntity.getTeamId(), notifyTaskEntity.getParameterJson());
                        return NotifyTaskHTTPEnumVO.SUCCESS.getCode();
                    }

                    if (isMqNotify(notifyTarget)) {
                        log.info("拼团回调通知-MQ routingKey:{} payload:{}", resolveRoutingKey(notifyTarget), notifyTaskEntity.getParameterJson());
                        eventPublisher.publish(resolveRoutingKey(notifyTarget), notifyTaskEntity.getParameterJson());
                        return NotifyTaskHTTPEnumVO.SUCCESS.getCode();
                    }

                    log.info("拼团回调通知-HTTP url:{} payload:{}", notifyTarget, notifyTaskEntity.getParameterJson());
                    return groupBuyNotifyService.groupBuyNotify(notifyTarget, notifyTaskEntity.getParameterJson());
                } finally {
                    if (lock.isLocked() && lock.isHeldByCurrentThread()) {
                        lock.unlock();
                    }
                }
            }
            return NotifyTaskHTTPEnumVO.NULL.getCode();
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            log.error("拼团回调通知被中断 target:{}", notifyTaskEntity.getNotifyUrl(), e);
            return NotifyTaskHTTPEnumVO.NULL.getCode();
        } catch (Exception e) {
            log.error("拼团回调通知失败 target:{} payload:{}", notifyTaskEntity.getNotifyUrl(), notifyTaskEntity.getParameterJson(), e);
            return NotifyTaskHTTPEnumVO.ERROR.getCode();
        }
    }

    private boolean isMqNotify(String notifyTarget) {
        return StringUtils.startsWithIgnoreCase(notifyTarget, MQ_NOTIFY_PREFIX);
    }

    private String resolveRoutingKey(String notifyTarget) {
        String routingKey = StringUtils.removeStartIgnoreCase(notifyTarget, MQ_NOTIFY_PREFIX);
        return StringUtils.defaultIfBlank(routingKey, DEFAULT_TEAM_SUCCESS_ROUTING_KEY);
    }
}
