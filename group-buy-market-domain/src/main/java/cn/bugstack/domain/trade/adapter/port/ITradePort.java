package cn.bugstack.domain.trade.adapter.port;


import cn.bugstack.domain.trade.model.entity.NotifyTaskEntity;

public interface ITradePort {

    String groupBuyNotify(NotifyTaskEntity  notifyTaskEntity) throws Exception;



}
