package cn.bugstack.domain.order.adapter.repository;

public interface INotifyConsumeAuditRepository {

    boolean isSucceeded(String sourceNotifyTaskUuid, String eventType, String outTradeNo);

    void markProcessing(String sourceNotifyTaskUuid, String eventType, String teamId, String outTradeNo);

    void markSucceeded(String sourceNotifyTaskUuid, String eventType, String teamId, String outTradeNo);

    void markFailed(
            String sourceNotifyTaskUuid,
            String eventType,
            String teamId,
            String outTradeNo,
            String lastError
    );
}
