package cn.bugstack.domain.order.service;

import cn.bugstack.domain.order.adapter.repository.INotifyConsumeAuditRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import javax.annotation.Resource;
import java.util.Collections;
import java.util.List;

@Service
public class OrderNotificationConsumeService {

    @Resource
    private IOrderService orderService;
    @Resource
    private INotifyConsumeAuditRepository consumeAuditRepository;

    @Transactional(rollbackFor = Exception.class)
    public void consumeTeamSuccess(
            String sourceNotifyTaskUuid,
            String teamId,
            List<String> outTradeNoList
    ) {
        for (String outTradeNo : outTradeNoList) {
            if (consumeAuditRepository.isSucceeded(sourceNotifyTaskUuid, "TEAM_SUCCESS", outTradeNo)) {
                continue;
            }
            orderService.changeOrderMarketSettlement(Collections.singletonList(outTradeNo));
            consumeAuditRepository.markSucceeded(
                    sourceNotifyTaskUuid, "TEAM_SUCCESS", teamId, outTradeNo
            );
        }
    }

    @Transactional(rollbackFor = Exception.class)
    public void consumeTeamRefund(
            String sourceNotifyTaskUuid,
            String teamId,
            String userId,
            String outTradeNo
    ) throws Exception {
        if (consumeAuditRepository.isSucceeded(sourceNotifyTaskUuid, "TEAM_REFUND", outTradeNo)) {
            return;
        }
        boolean completed = orderService.refundPayOrder(userId, outTradeNo, sourceNotifyTaskUuid);
        if (!completed) {
            throw new IllegalStateException("mall refund was not completed");
        }
        consumeAuditRepository.markSucceeded(
                sourceNotifyTaskUuid, "TEAM_REFUND", teamId, outTradeNo
        );
    }
}
