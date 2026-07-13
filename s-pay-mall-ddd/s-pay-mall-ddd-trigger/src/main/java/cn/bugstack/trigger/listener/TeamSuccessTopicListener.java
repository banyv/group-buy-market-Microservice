package cn.bugstack.trigger.listener;

import cn.bugstack.api.dto.NotifyRequestDTO;
import cn.bugstack.domain.order.adapter.repository.INotifyConsumeAuditRepository;
import cn.bugstack.domain.order.service.OrderNotificationConsumeService;
import com.alibaba.fastjson.JSON;
import lombok.extern.slf4j.Slf4j;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.messaging.handler.annotation.Header;
import org.springframework.stereotype.Component;

import javax.annotation.Resource;
import java.util.List;

@Slf4j
@Component
public class TeamSuccessTopicListener {

    private static final String EVENT_TYPE = "TEAM_SUCCESS";

    @Resource
    private OrderNotificationConsumeService notificationConsumeService;
    @Resource
    private INotifyConsumeAuditRepository consumeAuditRepository;

    @RabbitListener(
            queues = "${spring.rabbitmq.config.consumer.topic_team_success.queue}",
            containerFactory = "teamSuccessNotificationRabbitListenerContainerFactory"
    )
    public void listener(
            String message,
            @Header(value = "x-notify-task-uuid", required = false) String taskUuid,
            @Header(value = "x-team-id", required = false) String headerTeamId
    ) {
        NotifyRequestDTO request = JSON.parseObject(message, NotifyRequestDTO.class);
        List<String> outTradeNoList = request == null ? null : request.getOutTradeNoList();
        String teamId = headerTeamId != null ? headerTeamId : request == null ? null : request.getTeamId();
        if (taskUuid == null || taskUuid.trim().isEmpty() || outTradeNoList == null || outTradeNoList.isEmpty()) {
            throw new IllegalArgumentException("team-success message is missing audit correlation data");
        }

        for (String outTradeNo : outTradeNoList) {
            consumeAuditRepository.markProcessing(taskUuid, EVENT_TYPE, teamId, outTradeNo);
        }
        try {
            notificationConsumeService.consumeTeamSuccess(taskUuid, teamId, outTradeNoList);
        } catch (Exception ex) {
            for (String outTradeNo : outTradeNoList) {
                consumeAuditRepository.markFailed(
                        taskUuid, EVENT_TYPE, teamId, outTradeNo, ex.getClass().getSimpleName()
                );
            }
            log.error("team-success consumption failed taskUuid:{}", taskUuid, ex);
            throw new IllegalStateException("team-success consumption failed", ex);
        }
    }
}
