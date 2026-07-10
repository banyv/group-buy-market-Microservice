package cn.bugstack.domain.order.service;


// 代码导读：这个订单服务承接商城下单、支付、查询、退单退款等核心业务流程。
import cn.bugstack.domain.order.adapter.port.IProductPort;
import cn.bugstack.domain.order.adapter.repository.IOrderRepository;
import cn.bugstack.domain.order.model.aggregate.CreateOrderAggregate;
import cn.bugstack.domain.order.model.entity.MarketPayDiscountEntity;
import cn.bugstack.domain.order.model.entity.OrderEntity;
import cn.bugstack.domain.order.model.entity.PayOrderEntity;
import cn.bugstack.domain.order.model.entity.ProductEntity;
import cn.bugstack.domain.order.model.entity.ShopCartEntity;
import cn.bugstack.domain.order.model.valobj.MarketTypeVO;
import cn.bugstack.domain.order.model.valobj.OrderStatusVO;
import com.alipay.api.AlipayApiException;
import lombok.extern.slf4j.Slf4j;

import java.math.BigDecimal;
import java.util.List;

@Slf4j
public abstract class AbstractOrderService implements IOrderService {

    protected final IOrderRepository repository;

    protected final IProductPort port;

    public AbstractOrderService(IOrderRepository repository, IProductPort port) {
        this.repository = repository;
        this.port = port;
    }

    @Override
    public PayOrderEntity createOrder(ShopCartEntity shopCartEntity) throws Exception {
        // 先查是否已有同类型未支付订单，避免用户重复点击时反复创建新订单。
        OrderEntity unpaidOrderEntity = repository.queryUnPayOrder(shopCartEntity);

        if (null != unpaidOrderEntity && OrderStatusVO.PAY_WAIT.equals(unpaidOrderEntity.getOrderStatusVO())) {
            log.info("create order found existing PAY_WAIT order userId:{} productId:{} orderId:{}", shopCartEntity.getUserId(), shopCartEntity.getProductId(), unpaidOrderEntity.getOrderId());
            PayOrderEntity payOrderEntity = recreatePayOrder(shopCartEntity, unpaidOrderEntity);
            // 已有待支付订单不能直接复用旧 payUrl，这里重新向支付宝生成表单，避免旧签名或旧时间戳失效。
            return PayOrderEntity.builder()
                    .orderId(payOrderEntity.getOrderId())
                    .payUrl(payOrderEntity.getPayUrl())
                    .build();
        } else if (null != unpaidOrderEntity && OrderStatusVO.CREATE.equals(unpaidOrderEntity.getOrderStatusVO())) {
            log.info("create order found existing CREATE order userId:{} productId:{} orderId:{}", shopCartEntity.getUserId(), shopCartEntity.getProductId(), unpaidOrderEntity.getOrderId());
            PayOrderEntity payOrderEntity = recreatePayOrder(shopCartEntity, unpaidOrderEntity);
            return PayOrderEntity.builder()
                    .orderId(payOrderEntity.getOrderId())
                    .payUrl(payOrderEntity.getPayUrl())
                    .build();
        }

        ProductEntity productEntity = port.queryProductByProductId(shopCartEntity.getProductId());
        OrderEntity orderEntity = CreateOrderAggregate.buildOrderEntity(productEntity.getProductId(), productEntity.getProductName(), shopCartEntity.getMarketTypeVO().getCode());

        MarketPayDiscountEntity marketPayDiscountEntity = null;
        if (MarketTypeVO.GROUP_BUY_MARKET.equals(shopCartEntity.getMarketTypeVO())) {
            marketPayDiscountEntity = this.lockMarketPayOrder(shopCartEntity.getUserId(),
                    shopCartEntity.getTeamId(),
                    shopCartEntity.getActivityId(),
                    shopCartEntity.getProductId(),
                    orderEntity.getOrderId());
        }

        CreateOrderAggregate orderAggregate = CreateOrderAggregate.builder()
                .userId(shopCartEntity.getUserId())
                .productEntity(productEntity)
                .orderEntity(orderEntity)
                .build();

        this.doSaveOrder(orderAggregate);

        PayOrderEntity payOrderEntity = doPrepayOrder(shopCartEntity.getUserId(),
                productEntity.getProductId(),
                productEntity.getProductName(),
                orderEntity.getOrderId(),
                productEntity.getPrice(),
                marketPayDiscountEntity);

        log.info("create order complete userId:{} productId:{} orderId:{}", shopCartEntity.getUserId(), productEntity.getProductId(), orderEntity.getOrderId());

        return PayOrderEntity.builder()
                .orderId(orderEntity.getOrderId())
                .payUrl(payOrderEntity.getPayUrl())
                .build();
    }

    private PayOrderEntity recreatePayOrder(ShopCartEntity shopCartEntity, OrderEntity unpaidOrderEntity) throws AlipayApiException {
        if (MarketTypeVO.GROUP_BUY_MARKET.getCode().equals(unpaidOrderEntity.getMarketType())) {
            MarketPayDiscountEntity marketPayDiscountEntity = buildMarketPayDiscountEntity(unpaidOrderEntity);
            if (null == marketPayDiscountEntity) {
                try {
                    marketPayDiscountEntity = this.lockMarketPayOrder(shopCartEntity.getUserId(),
                            shopCartEntity.getTeamId(),
                            shopCartEntity.getActivityId(),
                            shopCartEntity.getProductId(),
                            unpaidOrderEntity.getOrderId());
                } catch (RuntimeException e) {
                    repository.changeOrderClose(unpaidOrderEntity.getOrderId());
                    throw e;
                }
            }

            return doPrepayOrder(shopCartEntity.getUserId(),
                    shopCartEntity.getProductId(),
                    unpaidOrderEntity.getProductName(),
                    unpaidOrderEntity.getOrderId(),
                    unpaidOrderEntity.getTotalAmount(),
                    marketPayDiscountEntity);
        }

        return doPrepayOrder(shopCartEntity.getUserId(),
                shopCartEntity.getProductId(),
                unpaidOrderEntity.getProductName(),
                unpaidOrderEntity.getOrderId(),
                unpaidOrderEntity.getTotalAmount());
    }

    private MarketPayDiscountEntity buildMarketPayDiscountEntity(OrderEntity orderEntity) {
        if (null == orderEntity.getTotalAmount()
                || null == orderEntity.getMarketDeductionAmount()
                || null == orderEntity.getPayAmount()) {
            return null;
        }

        if (BigDecimal.ZERO.compareTo(orderEntity.getMarketDeductionAmount()) >= 0
                || orderEntity.getPayAmount().compareTo(orderEntity.getTotalAmount()) >= 0) {
            return null;
        }

        return MarketPayDiscountEntity.builder()
                .originalPrice(orderEntity.getTotalAmount())
                .deductionPrice(orderEntity.getMarketDeductionAmount())
                .payPrice(orderEntity.getPayAmount())
                .build();
    }

    protected abstract void doSaveOrder(CreateOrderAggregate orderAggregate);

    protected abstract MarketPayDiscountEntity lockMarketPayOrder(String userId, String teamId, Long activityId, String productId, String orderId);

    protected abstract PayOrderEntity doPrepayOrder(String userId, String productId, String productName, String orderId, BigDecimal totalAmount) throws AlipayApiException;

    protected abstract PayOrderEntity doPrepayOrder(String userId, String productId, String productName, String orderId, BigDecimal totalAmount, MarketPayDiscountEntity marketPayDiscountEntity) throws AlipayApiException;

    @Override
    public List<OrderEntity> queryUserOrderList(String userId, Long lastId, Integer pageSize) {
        return repository.queryUserOrderList(userId, lastId, pageSize);
    }

}
