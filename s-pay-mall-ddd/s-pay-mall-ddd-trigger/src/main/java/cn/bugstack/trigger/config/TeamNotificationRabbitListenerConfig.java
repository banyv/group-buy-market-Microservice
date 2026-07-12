package cn.bugstack.trigger.config;

import org.aopalliance.aop.Advice;
import org.springframework.amqp.rabbit.config.RetryInterceptorBuilder;
import org.springframework.amqp.rabbit.config.SimpleRabbitListenerContainerFactory;
import org.springframework.amqp.rabbit.connection.ConnectionFactory;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.amqp.rabbit.retry.RepublishMessageRecoverer;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * Keeps existing business queues immutable while routing exhausted consumer retries to DLQ.
 */
@Configuration
public class TeamNotificationRabbitListenerConfig {

    private static final String DEAD_LETTER_EXCHANGE = "s_pay_mall_dead_letter_exchange";

    @Bean("teamNotificationRabbitListenerContainerFactory")
    public SimpleRabbitListenerContainerFactory teamNotificationRabbitListenerContainerFactory(
            ConnectionFactory connectionFactory,
            RabbitTemplate rabbitTemplate
    ) {
        SimpleRabbitListenerContainerFactory factory = new SimpleRabbitListenerContainerFactory();
        factory.setConnectionFactory(connectionFactory);
        factory.setPrefetchCount(1);
        factory.setDefaultRequeueRejected(false);
        factory.setAdviceChain(retryAdvice(rabbitTemplate));
        return factory;
    }

    private Advice retryAdvice(RabbitTemplate rabbitTemplate) {
        return RetryInterceptorBuilder.stateless()
                .maxAttempts(3)
                .backOffOptions(1000, 2.0, 10000)
                .recoverer(new RepublishMessageRecoverer(
                        rabbitTemplate,
                        DEAD_LETTER_EXCHANGE,
                        "error."
                ))
                .build();
    }
}
