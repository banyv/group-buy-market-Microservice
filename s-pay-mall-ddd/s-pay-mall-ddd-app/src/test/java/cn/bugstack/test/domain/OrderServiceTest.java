package cn.bugstack.test.domain;


// 代码导读：这个测试类用来验证项目里的某段业务链路，重点看测试方法准备了什么数据、调用了哪个服务、最后断言什么结果。
import cn.bugstack.domain.order.model.entity.PayOrderEntity;
import cn.bugstack.domain.order.model.entity.ShopCartEntity;
import cn.bugstack.domain.order.service.IOrderService;
import com.alibaba.fastjson.JSON;
import lombok.extern.slf4j.Slf4j;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.junit4.SpringRunner;

import javax.annotation.Resource;

@Slf4j
@RunWith(SpringRunner.class)
@SpringBootTest
public class OrderServiceTest {

        @Resource
        private IOrderService orderService;

        @Test
        public void test_createOrder() throws Exception {
            ShopCartEntity shopCartEntity = new ShopCartEntity();
            shopCartEntity.setUserId("xiaofuge");
            shopCartEntity.setProductId("10001");
            PayOrderEntity payOrderEntity = orderService.createOrder(shopCartEntity);
            log.info("请求参数:{}", JSON.toJSONString(shopCartEntity));
            log.info("测试结果:{}", JSON.toJSONString(payOrderEntity));
        }



}
