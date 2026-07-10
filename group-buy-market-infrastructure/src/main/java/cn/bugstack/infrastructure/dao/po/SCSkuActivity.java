package cn.bugstack.infrastructure.dao.po;



// 代码导读：这个 PO 对应数据库表结构，主要给 MyBatis 做字段映射，不承载复杂业务判断。
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.Date;

@Data
@Builder
@AllArgsConstructor
@NoArgsConstructor
public class SCSkuActivity {

    private Long id;
    private String source;
    private String channel;
    private Long activityId;
    private String goodsId;
    private Date createTime;
    private Date updateTime;





}
