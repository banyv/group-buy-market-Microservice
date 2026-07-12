package cn.bugstack.trigger.config;

import org.springframework.amqp.core.Binding;
import org.springframework.amqp.core.BindingBuilder;
import org.springframework.amqp.core.DirectExchange;
import org.springframework.amqp.core.Queue;
import org.springframework.amqp.core.QueueBuilder;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class RabbitConsumerTopologyConfig {

    private static final String DEAD_LETTER_EXCHANGE = "s_pay_mall_dead_letter_exchange";

    @Value("${spring.rabbitmq.config.consumer.topic_team_success.queue}")
    private String teamSuccessQueue;
    @Value("${spring.rabbitmq.config.consumer.topic_team_success.routing_key}")
    private String teamSuccessRoutingKey;
    @Value("${spring.rabbitmq.config.consumer.topic_team_refund.queue}")
    private String teamRefundQueue;
    @Value("${spring.rabbitmq.config.consumer.topic_team_refund.routing_key}")
    private String teamRefundRoutingKey;

    @Bean
    public DirectExchange mallDeadLetterExchange() {
        return new DirectExchange(DEAD_LETTER_EXCHANGE, true, false);
    }

    @Bean
    public Queue teamSuccessDeadLetterQueue() {
        return QueueBuilder.durable(teamSuccessQueue + ".dlq").build();
    }

    @Bean
    public Queue teamRefundDeadLetterQueue() {
        return QueueBuilder.durable(teamRefundQueue + ".dlq").build();
    }

    @Bean
    public Binding teamSuccessDeadLetterBinding() {
        return BindingBuilder.bind(teamSuccessDeadLetterQueue())
                .to(mallDeadLetterExchange())
                .with("error." + teamSuccessRoutingKey);
    }

    @Bean
    public Binding teamRefundDeadLetterBinding() {
        return BindingBuilder.bind(teamRefundDeadLetterQueue())
                .to(mallDeadLetterExchange())
                .with("error." + teamRefundRoutingKey);
    }
}
