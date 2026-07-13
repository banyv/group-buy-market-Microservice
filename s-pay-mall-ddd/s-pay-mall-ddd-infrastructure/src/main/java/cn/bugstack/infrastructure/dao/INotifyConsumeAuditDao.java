package cn.bugstack.infrastructure.dao;

import cn.bugstack.infrastructure.dao.po.NotifyConsumeAudit;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

@Mapper
public interface INotifyConsumeAuditDao {

    NotifyConsumeAudit queryByNotifyTaskEventAndOrder(
            @Param("sourceNotifyTaskUuid") String sourceNotifyTaskUuid,
            @Param("eventType") String eventType,
            @Param("outTradeNo") String outTradeNo
    );

    void upsertProcessing(NotifyConsumeAudit audit);

    void upsertSucceeded(NotifyConsumeAudit audit);

    void upsertFailed(NotifyConsumeAudit audit);
}
