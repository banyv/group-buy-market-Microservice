package cn.bugstack.trigger.listener;

import cn.bugstack.domain.order.adapter.repository.INotifyConsumeAuditRepository;
import cn.bugstack.domain.order.service.OrderNotificationConsumeService;
import org.junit.Test;
import org.springframework.test.util.ReflectionTestUtils;

import static org.junit.Assert.fail;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;

public class RefundSuccessTopicListenerTest {

    @Test
    public void failedConsumptionPersistsFailureAndPropagatesForRetry() throws Exception {
        OrderNotificationConsumeService consumeService = mock(OrderNotificationConsumeService.class);
        INotifyConsumeAuditRepository auditRepository = mock(INotifyConsumeAuditRepository.class);
        doThrow(new IllegalStateException("refund downstream failed"))
                .when(consumeService)
                .consumeTeamRefund("task-4", "TEAM-4", "user-4", "O-4");

        RefundSuccessTopicListener listener = new RefundSuccessTopicListener();
        ReflectionTestUtils.setField(listener, "notificationConsumeService", consumeService);
        ReflectionTestUtils.setField(listener, "consumeAuditRepository", auditRepository);

        try {
            listener.listener(
                    "{\"type\":\"paid_unformed\",\"userId\":\"user-4\",\"outTradeNo\":\"O-4\",\"teamId\":\"TEAM-4\"}",
                    "task-4",
                    "TEAM-4"
            );
            fail("the listener must reject the message so configured retry and DLQ apply");
        } catch (IllegalStateException expected) {
            verify(auditRepository).markProcessing("task-4", "TEAM_REFUND", "TEAM-4", "O-4");
            verify(auditRepository).markFailed(
                    "task-4", "TEAM_REFUND", "TEAM-4", "O-4", "IllegalStateException"
            );
        }
    }
}
