package cn.bugstack.domain.trade.service;


// 代码导读：这个接口定义通知任务补偿能力，用于定时重发 HTTP/MQ 回调。
import cn.bugstack.domain.trade.model.entity.NotifyTaskEntity;

import java.util.Map;

/**
 * 交易任务（MT/HTTP）服务接口
 *
 * @author xiaofuge bugstack.cn @小傅哥
 * 2025/7/12 21:15
 */
public interface ITradeTaskService {

    /**
     * 执行结算通知任务
     *
     * @return 结算数量
     * @throws Exception 异常
     */
    Map<String, Integer> execNotifyJob() throws Exception;

    /**
     * 执行结算通知任务
     *
     * @param teamId 指定结算组ID
     * @return 结算数量
     * @throws Exception 异常
     */
    Map<String, Integer> execNotifyJob(String teamId) throws Exception;

    /**
     * 执行结算通知任务
     *
     * @param notifyTaskEntity 通知任务对象
     * @return 结算数量
     * @throws Exception 异常
     */
    Map<String, Integer> execNotifyJob(NotifyTaskEntity notifyTaskEntity) throws Exception;

}
