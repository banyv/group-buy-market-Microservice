package cn.bugstack.trigger.config;

import org.junit.Test;
import org.springframework.test.util.ReflectionTestUtils;

import static org.junit.Assert.assertEquals;

public class RabbitConsumerTopologyConfigTest {

    @Test
    public void exhaustedRetriesRouteToDedicatedDlqWithoutRedeclaringBusinessQueues() {
        RabbitConsumerTopologyConfig config = new RabbitConsumerTopologyConfig();
        ReflectionTestUtils.setField(config, "teamSuccessQueue", "team.success");
        ReflectionTestUtils.setField(config, "teamRefundQueue", "team.refund");
        ReflectionTestUtils.setField(config, "teamSuccessRoutingKey", "topic.team_success");
        ReflectionTestUtils.setField(config, "teamRefundRoutingKey", "topic.team_refund");

        assertEquals("team.success.dlq", config.teamSuccessDeadLetterQueue().getName());
        assertEquals("team.refund.dlq", config.teamRefundDeadLetterQueue().getName());
        assertEquals("error.topic.team_success", config.teamSuccessDeadLetterBinding().getRoutingKey());
        assertEquals("error.topic.team_refund", config.teamRefundDeadLetterBinding().getRoutingKey());
    }
}
