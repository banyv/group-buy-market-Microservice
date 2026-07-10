package cn.bugstack.domain.trade.adapter.port;



// 代码导读：这个端口接口定义领域层访问外部系统的能力，把业务规则和外部调用细节隔开。
import cn.bugstack.domain.trade.model.entity.NotifyTaskEntity;

public interface ITradePort {

    String groupBuyNotify(NotifyTaskEntity  notifyTaskEntity) throws Exception;



}
