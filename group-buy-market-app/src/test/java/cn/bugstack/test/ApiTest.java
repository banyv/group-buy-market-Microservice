package cn.bugstack.test;


// 代码导读：这个测试类用来验证项目里的某段业务链路，重点看测试方法准备了什么数据、调用了哪个服务、最后断言什么结果。
import cn.bugstack.infrastructure.event.EventPublisher;
import lombok.extern.slf4j.Slf4j;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.junit4.SpringRunner;

import javax.annotation.Resource;
import java.util.concurrent.CountDownLatch;
import java.util.function.Supplier;

@Slf4j
@RunWith(SpringRunner.class)
@SpringBootTest
public class ApiTest {

    @Resource
    private EventPublisher publisher;

    @Value("${spring.rabbitmq.config.producer.topic_team_success.routing_key}")
    private String routingKey;

    @Test
    public void test_rabbitmq() throws InterruptedException {
        CountDownLatch countDownLatch = new CountDownLatch(1);

        publisher.publish(routingKey, "订单结算：ORD-20231234");
        publisher.publish(routingKey, "订单结算：ORD-20231235");
        publisher.publish(routingKey, "订单结算：ORD-20231236");
        publisher.publish(routingKey, "订单结算：ORD-20231237");
        publisher.publish(routingKey, "订单结算：ORD-20231238");

        // 等待，消息消费。测试后，可主动关闭。
        countDownLatch.await();
    }

    @Test
    public void test_Supplier(){
        // 创建一个 Supplier 实例，返回一个字符串
        Supplier<String> stringSupplier = () -> "Hello, XFG!";

        // 使用 get() 方法获取 Supplier 提供的值
        String result = stringSupplier.get();

        // 输出结果
        System.out.println(result);

        // 另一个示例，使用 Supplier 提供当前时间
        Supplier<Long> currentTimeSupplier = System::currentTimeMillis;

        // 获取当前时间
        Long currentTime = currentTimeSupplier.get();

        // 输出当前时间
        System.out.println("Current time in milliseconds: " + currentTime);
    }

}
