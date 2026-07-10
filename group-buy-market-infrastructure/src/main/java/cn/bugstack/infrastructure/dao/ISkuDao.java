package cn.bugstack.infrastructure.dao;


// 代码导读：这个 DAO 是 MyBatis 的数据库访问入口，方法名对应 mapper 里的 SQL。
import cn.bugstack.infrastructure.dao.po.Sku;
import org.apache.ibatis.annotations.Mapper;

/**
 * @author Fuzhengwei bugstack.cn @小傅哥
 * @description 商品查询
 * @create 2024-12-21 10:48
 */
@Mapper
public interface ISkuDao {

    Sku querySkuByGoodsId(String goodsId);

}
