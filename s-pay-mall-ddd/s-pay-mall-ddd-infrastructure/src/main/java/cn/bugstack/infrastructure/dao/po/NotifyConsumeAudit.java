package cn.bugstack.infrastructure.dao.po;

import lombok.Data;

import java.util.Date;

@Data
public class NotifyConsumeAudit {
    private Long id;
    private String sourceNotifyTaskUuid;
    private String eventType;
    private String teamId;
    private String outTradeNo;
    private String status;
    private Integer attemptCount;
    private String lastError;
    private Date processedAt;
    private Date createTime;
    private Date updateTime;
}
