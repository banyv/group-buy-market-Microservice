package cn.bugstack.trigger.listener;


// 代码导读：这个监听器消费拼团退单成功 MQ，已支付订单会在这里继续调用支付宝退款。
import cn.bugstack.api.dto.TeamRefundSuccessRequestDTO;
import cn.bugstack.domain.order.adapter.repository.INotifyConsumeAuditRepository;
import cn.bugstack.domain.order.service.OrderNotificationConsumeService;
import cn.bugstack.domain.order.service.IOrderService;
import com.alibaba.fastjson.JSON;
import com.alipay.api.AlipayApiException;
import lombok.extern.slf4j.Slf4j;
import org.springframework.amqp.core.ExchangeTypes;
import org.springframework.amqp.rabbit.annotation.Exchange;
import org.springframework.amqp.rabbit.annotation.Queue;
import org.springframework.amqp.rabbit.annotation.QueueBinding;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.messaging.handler.annotation.Header;
import org.springframework.stereotype.Component;

import javax.annotation.Resource;

@Slf4j
@Component
public class RefundSuccessTopicListener {

    private static final String EVENT_TYPE = "TEAM_REFUND";

    @Resource
    private IOrderService orderService;
    @Resource
    private OrderNotificationConsumeService notificationConsumeService;
    @Resource
    private INotifyConsumeAuditRepository consumeAuditRepository;

    @Deprecated
    public void legacyListener(String message) {
        try {
            log.info("退单回调，发起退款 {}", message);
            TeamRefundSuccessRequestDTO requestDTO = JSON.parseObject(message, TeamRefundSuccessRequestDTO.class);
            String type = requestDTO.getType();
            if ("paid_unformed".equals(type) || "paid_formed".equals(type)) {
                // 只有已支付类型才需要调支付宝退款；未支付释放坑位不涉及资金退回。
                orderService.refundPayOrder(requestDTO.getUserId(), requestDTO.getOutTradeNo());
            }
        } catch (AlipayApiException ex) {
            throw new RuntimeException(ex);
        } catch (Exception e) {
            log.error("拼团回调，退单完成，退款失败 {}", message, e);
        }
    }

    @RabbitListener(
            queues = "${spring.rabbitmq.config.consumer.topic_team_refund.queue}",
            containerFactory = "teamRefundNotificationRabbitListenerContainerFactory"
    )
    public void listener(
            String message,
            @Header(value = "x-notify-task-uuid", required = false) String taskUuid,
            @Header(value = "x-team-id", required = false) String headerTeamId
    ) {
        TeamRefundSuccessRequestDTO request = JSON.parseObject(message, TeamRefundSuccessRequestDTO.class);
        if (request == null || taskUuid == null || taskUuid.trim().isEmpty() || request.getOutTradeNo() == null) {
            throw new IllegalArgumentException("team-refund message is missing audit correlation data");
        }
        String teamId = headerTeamId != null ? headerTeamId : request.getTeamId();
        String outTradeNo = request.getOutTradeNo();
        consumeAuditRepository.markProcessing(taskUuid, EVENT_TYPE, teamId, outTradeNo);
        try {
            String type = request.getType();
            if ("paid_unformed".equals(type) || "paid_formed".equals(type)) {
                notificationConsumeService.consumeTeamRefund(
                        taskUuid, teamId, request.getUserId(), outTradeNo
                );
            } else {
                consumeAuditRepository.markSucceeded(taskUuid, EVENT_TYPE, teamId, outTradeNo);
            }
        } catch (Exception ex) {
            consumeAuditRepository.markFailed(
                    taskUuid, EVENT_TYPE, teamId, outTradeNo, ex.getClass().getSimpleName()
            );
            log.error("team-refund consumption failed taskUuid:{}", taskUuid, ex);
            throw new IllegalStateException("team-refund consumption failed", ex);
        }
    }

}
