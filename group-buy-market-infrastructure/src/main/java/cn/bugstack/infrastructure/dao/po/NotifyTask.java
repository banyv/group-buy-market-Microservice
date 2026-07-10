package cn.bugstack.infrastructure.dao.po;


// 代码导读：这个 PO 对应数据库表结构，主要给 MyBatis 做字段映射，不承载复杂业务判断。
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.Date;

/**
 * @author Fuzhengwei bugstack.cn @小傅哥
 * @description 通知回调任务
 * @create 2025-01-26 18:19
 *
 * 核心表结构：notify_task —— 本地消息表
这是整个通知补偿系统的基石。
 */
@Data
@Builder
@AllArgsConstructor
@NoArgsConstructor
public class NotifyTask {

    /** 自增ID */
    private Long id;
    /** 活动ID */
    private Long activityId;
    /** 拼单组队ID */
    private String teamId;
    /** 回调种类 */
    private String notifyCategory;
    /** 回调类型 */
    private String notifyType;
    /** 回调消息 */
    private String notifyMQ;
    /** 回调接口 */
    private String notifyUrl;
    /** 回调次数 */
    private Integer notifyCount;
    /** 回调状态【0初始、1完成、2重试、3失败】 */
    private Integer notifyStatus;
    /** 参数对象 */
    private String parameterJson;
    /** 唯一标识 */
    private String uuid;
    /** 创建时间 */
    private Date createTime;
    /** 更新时间 */
    private Date updateTime;



// 这个 uuid 有两个作用：

// 数据库唯一约束：防止同一笔业务重复插通知任务
// Redis 分布式锁 key：notify_job_lock_key_ + uuid，防止多机同时执行同一通知



}
