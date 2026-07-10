package cn.bugstack.domain.order.model.aggregate;



// 代码导读：这个聚合对象把一次业务操作需要的多个实体打包在一起，方便领域服务和仓储层整体处理。
import cn.bugstack.domain.order.model.entity.OrderEntity;
import cn.bugstack.domain.order.model.entity.ProductEntity;
import cn.bugstack.domain.order.model.valobj.OrderStatusVO;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;
import org.apache.commons.lang3.RandomStringUtils;

import java.util.Date;

@Data
@Builder
@AllArgsConstructor
@NoArgsConstructor
public class CreateOrderAggregate {
    private String userId;
    private ProductEntity productEntity;;
    private OrderEntity orderEntity;


    public static OrderEntity buildOrderEntity(String productId, String productName, Integer code){
        return OrderEntity.builder()
                .productId(productId)
                .productName(productName)
                .orderId(RandomStringUtils.randomNumeric(12))
                .orderTime(new Date())
                .orderStatusVO(OrderStatusVO.CREATE)
                .marketType(code)
                .build();


    }






}
