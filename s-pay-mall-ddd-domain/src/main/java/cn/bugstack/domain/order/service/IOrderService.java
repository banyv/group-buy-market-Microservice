package cn.bugstack.domain.order.service;

import cn.bugstack.domain.order.model.entity.PayOrderEntity;
import cn.bugstack.domain.order.model.entity.ShopCartEntity;

public interface IOrderService {
    PayOrderEntity createOrder(ShopCartEntity shopCartEntity)throws Exception;


}
