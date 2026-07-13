package cn.bugstack.infrastructure.adapter.repository;

import cn.bugstack.domain.order.adapter.repository.INotifyConsumeAuditRepository;
import cn.bugstack.infrastructure.dao.INotifyConsumeAuditDao;
import cn.bugstack.infrastructure.dao.po.NotifyConsumeAudit;
import org.springframework.stereotype.Repository;

import javax.annotation.Resource;

@Repository
public class NotifyConsumeAuditRepository implements INotifyConsumeAuditRepository {

    private static final String SUCCEEDED = "SUCCEEDED";

    @Resource
    private INotifyConsumeAuditDao auditDao;

    @Override
    public boolean isSucceeded(String sourceNotifyTaskUuid, String eventType, String outTradeNo) {
        NotifyConsumeAudit audit = auditDao.queryByNotifyTaskEventAndOrder(
                sourceNotifyTaskUuid, eventType, outTradeNo
        );
        return audit != null && SUCCEEDED.equals(audit.getStatus());
    }

    @Override
    public void markProcessing(String sourceNotifyTaskUuid, String eventType, String teamId, String outTradeNo) {
        auditDao.upsertProcessing(audit(sourceNotifyTaskUuid, eventType, teamId, outTradeNo, null));
    }

    @Override
    public void markSucceeded(String sourceNotifyTaskUuid, String eventType, String teamId, String outTradeNo) {
        auditDao.upsertSucceeded(audit(sourceNotifyTaskUuid, eventType, teamId, outTradeNo, null));
    }

    @Override
    public void markFailed(
            String sourceNotifyTaskUuid,
            String eventType,
            String teamId,
            String outTradeNo,
            String lastError
    ) {
        auditDao.upsertFailed(audit(sourceNotifyTaskUuid, eventType, teamId, outTradeNo, truncate(lastError)));
    }

    private NotifyConsumeAudit audit(
            String sourceNotifyTaskUuid,
            String eventType,
            String teamId,
            String outTradeNo,
            String lastError
    ) {
        NotifyConsumeAudit audit = new NotifyConsumeAudit();
        audit.setSourceNotifyTaskUuid(sourceNotifyTaskUuid);
        audit.setEventType(eventType);
        audit.setTeamId(teamId);
        audit.setOutTradeNo(outTradeNo);
        audit.setLastError(lastError);
        return audit;
    }

    private String truncate(String value) {
        if (value == null) {
            return null;
        }
        return value.length() <= 500 ? value : value.substring(0, 500);
    }
}
