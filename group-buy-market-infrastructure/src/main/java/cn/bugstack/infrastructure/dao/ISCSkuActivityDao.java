package cn.bugstack.infrastructure.dao;



// 代码导读：这个 DAO 是 MyBatis 的数据库访问入口，方法名对应 mapper 里的 SQL。
import cn.bugstack.infrastructure.dao.po.SCSkuActivity;
import org.apache.ibatis.annotations.Mapper;

@Mapper
public interface ISCSkuActivityDao {

    SCSkuActivity querySCSkuActivityBySCGoodsId(SCSkuActivity sCSkuActivity);


}
