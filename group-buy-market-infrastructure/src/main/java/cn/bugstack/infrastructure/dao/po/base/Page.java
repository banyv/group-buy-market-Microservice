package cn.bugstack.infrastructure.dao.po.base;




// 代码导读：这个 PO 对应数据库表结构，主要给 MyBatis 做字段映射，不承载复杂业务判断。
public class Page {
    private Integer count;
    public Integer getCount(){return count;}
    public void setCount(Integer count){this.count = count;}


}
