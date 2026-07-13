package cn.bugstack.domain.order.service;

import cn.bugstack.domain.order.adapter.repository.INotifyConsumeAuditRepository;
import org.junit.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.Collections;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.fail;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doNothing;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

public class OrderNotificationConsumeServiceTest {

    @Test
    public void teamSuccessIsIdempotentAfterAuditSucceeds() {
        IOrderService orderService = mock(IOrderService.class);
        INotifyConsumeAuditRepository auditRepository = mock(INotifyConsumeAuditRepository.class);
        when(auditRepository.isSucceeded("task-1", "TEAM_SUCCESS", "O-1")).thenReturn(true);

        OrderNotificationConsumeService service = service(orderService, auditRepository);
        service.consumeTeamSuccess("task-1", "TEAM-1", Collections.singletonList("O-1"));

        verify(orderService, never()).changeOrderMarketSettlement(anyList());
        verify(auditRepository, never()).markSucceeded("task-1", "TEAM_SUCCESS", "TEAM-1", "O-1");
    }

    @Test
    public void teamSuccessWritesAuditAfterOrderSettlement() {
        IOrderService orderService = mock(IOrderService.class);
        INotifyConsumeAuditRepository auditRepository = mock(INotifyConsumeAuditRepository.class);
        when(auditRepository.isSucceeded("task-2", "TEAM_SUCCESS", "O-2")).thenReturn(false);
        doNothing().when(orderService).changeOrderMarketSettlement(Collections.singletonList("O-2"));

        OrderNotificationConsumeService service = service(orderService, auditRepository);
        service.consumeTeamSuccess("task-2", "TEAM-2", Collections.singletonList("O-2"));

        verify(orderService).changeOrderMarketSettlement(Collections.singletonList("O-2"));
        verify(auditRepository).markSucceeded("task-2", "TEAM_SUCCESS", "TEAM-2", "O-2");
    }

    @Test
    public void refundFailureIsPropagatedForRetryAndAuditFailure() throws Exception {
        IOrderService orderService = mock(IOrderService.class);
        INotifyConsumeAuditRepository auditRepository = mock(INotifyConsumeAuditRepository.class);
        when(auditRepository.isSucceeded("task-3", "TEAM_REFUND", "O-3")).thenReturn(false);
        when(orderService.refundPayOrder("user-3", "O-3", "task-3")).thenReturn(false);

        OrderNotificationConsumeService service = service(orderService, auditRepository);
        try {
            service.consumeTeamRefund("task-3", "TEAM-3", "user-3", "O-3");
            fail("a non-completed refund must trigger listener retry");
        } catch (IllegalStateException expected) {
            assertEquals("mall refund was not completed", expected.getMessage());
        }
        verify(auditRepository, never()).markSucceeded("task-3", "TEAM_REFUND", "TEAM-3", "O-3");
    }

    @Test
    public void refundRequestNumberIsStableAndBounded() {
        String first = OrderService.refundRequestNo("notify-task-uuid-1");
        String second = OrderService.refundRequestNo("notify-task-uuid-1");

        assertEquals(first, second);
        assertEquals(34, first.length());
    }

    private OrderNotificationConsumeService service(
            IOrderService orderService,
            INotifyConsumeAuditRepository auditRepository
    ) {
        OrderNotificationConsumeService service = new OrderNotificationConsumeService();
        ReflectionTestUtils.setField(service, "orderService", orderService);
        ReflectionTestUtils.setField(service, "consumeAuditRepository", auditRepository);
        return service;
    }
}
