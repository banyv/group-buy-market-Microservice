package cn.bugstack.domain.goods.adapter.repository;


// 代码导读：这个仓储接口定义领域层需要的数据能力，领域只依赖接口，不关心 MyBatis、Redis 或外部系统怎么实现。
/**
 * @author Fuzhengwei bugstack.cn @小傅哥
 * @description 结算仓储
 * @create 2025-02-15 09:12
 */
public interface IGoodsRepository {

    void changeOrderDealDone(String orderId);

}
