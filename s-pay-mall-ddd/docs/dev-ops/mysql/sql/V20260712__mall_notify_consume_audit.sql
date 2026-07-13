CREATE TABLE mall_notify_consume_audit (
    id BIGINT NOT NULL AUTO_INCREMENT,
    source_notify_task_uuid VARCHAR(128) NOT NULL,
    event_type VARCHAR(32) NOT NULL,
    team_id VARCHAR(64) NULL,
    out_trade_no VARCHAR(128) NOT NULL,
    status VARCHAR(16) NOT NULL,
    attempt_count INT NOT NULL DEFAULT 0,
    last_error VARCHAR(500) NULL,
    processed_at DATETIME NULL,
    create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    update_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_notify_event_order (source_notify_task_uuid, event_type, out_trade_no),
    KEY idx_order_event (out_trade_no, event_type),
    KEY idx_team_status (team_id, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='Mall MQ consumer audit';
