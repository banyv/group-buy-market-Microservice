import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.Statement;
import java.util.Base64;
import java.util.HashMap;
import java.util.Map;

/**
 * One-time development bootstrap for the read-only Agent evidence chain.
 * Secrets are supplied at runtime and are never written to this source file.
 */
final class BootstrapRealClosure {

    private static final String AGENT_USER = "s_pay_agent_ro";
    private static final String AUDIT_TABLE_SQL = "CREATE TABLE IF NOT EXISTS mall_notify_consume_audit ("
            + "id BIGINT NOT NULL AUTO_INCREMENT,"
            + "source_notify_task_uuid VARCHAR(128) NOT NULL,"
            + "event_type VARCHAR(32) NOT NULL,"
            + "team_id VARCHAR(64) NULL,"
            + "out_trade_no VARCHAR(128) NOT NULL,"
            + "status VARCHAR(16) NOT NULL,"
            + "attempt_count INT NOT NULL DEFAULT 0,"
            + "last_error VARCHAR(500) NULL,"
            + "processed_at DATETIME NULL,"
            + "create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,"
            + "update_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,"
            + "PRIMARY KEY (id),"
            + "UNIQUE KEY uk_notify_event_order (source_notify_task_uuid, event_type, out_trade_no),"
            + "KEY idx_order_event (out_trade_no, event_type),"
            + "KEY idx_team_status (team_id, status)"
            + ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='Mall MQ consumer audit'";

    private BootstrapRealClosure() {
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            throw new IllegalArgumentException(
                    "usage: BootstrapRealClosure <agent-env> <mall-yaml> <mysql-ro-password> <rabbit-ro-password>"
            );
        }
        Map<String, String> env = loadEnv(Paths.get(args[0]));
        RabbitConfig rabbit = loadRabbitConfig(Paths.get(args[1]));
        bootstrapMySql(env, args[2]);
        bootstrapRabbit(rabbit, args[3]);
        System.out.println("mysql_audit=ready mysql_readonly=ready rabbitmq_monitoring=ready");
    }

    private static void bootstrapMySql(Map<String, String> env, String readonlyPassword) throws Exception {
        String host = required(env, "S_PAY_AGENT_MALL_MYSQL_HOST");
        String port = required(env, "S_PAY_AGENT_MALL_MYSQL_PORT");
        String database = required(env, "S_PAY_AGENT_MALL_MYSQL_DATABASE");
        String username = required(env, "S_PAY_AGENT_MALL_MYSQL_USER");
        String password = required(env, "S_PAY_AGENT_MALL_MYSQL_PASSWORD");
        String jdbcUrl = "jdbc:mysql://" + host + ":" + port + "/" + database
                + "?useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=Asia%2FShanghai&characterEncoding=utf8";

        try (Connection connection = DriverManager.getConnection(jdbcUrl, username, password);
             Statement statement = connection.createStatement()) {
            statement.execute(AUDIT_TABLE_SQL);
            for (String userHost : new String[]{"127.0.0.1", "localhost"}) {
                statement.execute("CREATE USER IF NOT EXISTS '" + AGENT_USER + "'@'" + userHost
                        + "' IDENTIFIED BY '" + readonlyPassword + "'");
                statement.execute("ALTER USER '" + AGENT_USER + "'@'" + userHost
                        + "' IDENTIFIED BY '" + readonlyPassword + "'");
                statement.execute("REVOKE ALL PRIVILEGES, GRANT OPTION FROM '" + AGENT_USER + "'@'" + userHost + "'");
                statement.execute("GRANT SELECT ON `s-pay-mall`.* TO '" + AGENT_USER + "'@'" + userHost + "'");
                statement.execute("GRANT SELECT ON `group_buy_market`.* TO '" + AGENT_USER + "'@'" + userHost + "'");
            }
            statement.execute("FLUSH PRIVILEGES");
        }

        try (Connection connection = DriverManager.getConnection(jdbcUrl, AGENT_USER, readonlyPassword);
             PreparedStatement statement = connection.prepareStatement("SELECT 1");
             ResultSet ignored = statement.executeQuery()) {
            if (!ignored.next()) {
                throw new IllegalStateException("read-only MySQL verification returned no row");
            }
        }
    }

    private static void bootstrapRabbit(RabbitConfig rabbit, String readonlyPassword) throws Exception {
        String baseUrl = "http://" + rabbit.host + ":15672";
        put(baseUrl + "/api/users/" + AGENT_USER,
                "{\"password\":\"" + readonlyPassword + "\",\"tags\":\"monitoring\"}", rabbit);
        put(baseUrl + "/api/permissions/%2F/" + AGENT_USER,
                "{\"configure\":\"\",\"write\":\"\",\"read\":\"\"}", rabbit);
        get(baseUrl + "/api/overview", AGENT_USER, readonlyPassword);
        get(baseUrl + "/api/queues/%2F/s_pay_mall_queue_2_topic_team_success", AGENT_USER, readonlyPassword);
        get(baseUrl + "/api/queues/%2F/s_pay_mall_queue_2_topic_team_refund", AGENT_USER, readonlyPassword);
    }

    private static void put(String url, String payload, RabbitConfig config) throws Exception {
        HttpURLConnection connection = open(url, "PUT", config.username, config.password);
        connection.setDoOutput(true);
        connection.setRequestProperty("Content-Type", "application/json");
        connection.getOutputStream().write(payload.getBytes(StandardCharsets.UTF_8));
        requireSuccess(connection, url);
    }

    private static void get(String url, String username, String password) throws Exception {
        HttpURLConnection connection = open(url, "GET", username, password);
        requireSuccess(connection, url);
    }

    private static HttpURLConnection open(String value, String method, String username, String password) throws Exception {
        HttpURLConnection connection = (HttpURLConnection) new URL(value).openConnection();
        connection.setRequestMethod(method);
        connection.setConnectTimeout(5000);
        connection.setReadTimeout(5000);
        String credentials = username + ":" + password;
        connection.setRequestProperty("Authorization", "Basic " + Base64.getEncoder()
                .encodeToString(credentials.getBytes(StandardCharsets.UTF_8)));
        return connection;
    }

    private static void requireSuccess(HttpURLConnection connection, String url) throws Exception {
        int status = connection.getResponseCode();
        if (status < 200 || status >= 300) {
            InputStream stream = connection.getErrorStream();
            String detail = stream == null ? "" : read(stream);
            throw new IllegalStateException("RabbitMQ Management request failed " + status + " " + url + " " + detail);
        }
        try (InputStream stream = connection.getInputStream()) {
            read(stream);
        }
    }

    private static String read(InputStream stream) throws Exception {
        StringBuilder value = new StringBuilder();
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) {
                value.append(line);
            }
        }
        return value.toString();
    }

    private static Map<String, String> loadEnv(Path path) throws Exception {
        Map<String, String> values = new HashMap<>();
        for (String line : Files.readAllLines(path, StandardCharsets.UTF_8)) {
            String trimmed = line.trim();
            if (trimmed.isEmpty() || trimmed.startsWith("#") || !trimmed.contains("=")) {
                continue;
            }
            int equals = trimmed.indexOf('=');
            values.put(trimmed.substring(0, equals), trimmed.substring(equals + 1));
        }
        return values;
    }

    private static RabbitConfig loadRabbitConfig(Path path) throws Exception {
        String host = null;
        String username = null;
        String password = null;
        boolean rabbitBlock = false;
        int rabbitIndent = -1;
        for (String line : Files.readAllLines(path, StandardCharsets.UTF_8)) {
            String trimmed = line.trim();
            int indent = leadingWhitespace(line);
            if (trimmed.equals("rabbitmq:")) {
                rabbitBlock = true;
                rabbitIndent = indent;
                continue;
            }
            if (rabbitBlock && !trimmed.isEmpty() && indent <= rabbitIndent) {
                break;
            }
            if (!rabbitBlock || !trimmed.contains(":")) {
                continue;
            }
            int colon = trimmed.indexOf(':');
            String key = trimmed.substring(0, colon).trim();
            String value = trimmed.substring(colon + 1).trim();
            if ("host".equals(key) || "addresses".equals(key)) {
                host = value;
            } else if ("username".equals(key)) {
                username = value;
            } else if ("password".equals(key)) {
                password = value;
            }
        }
        if (host == null || username == null || password == null) {
            throw new IllegalStateException("Unable to read spring.rabbitmq credentials from mall development configuration");
        }
        return new RabbitConfig(host, username, password);
    }

    private static String required(Map<String, String> values, String key) {
        String value = values.get(key);
        if (value == null || value.isEmpty()) {
            throw new IllegalStateException("Missing " + key + " in Agent environment file");
        }
        return value;
    }

    private static int leadingWhitespace(String value) {
        int index = 0;
        while (index < value.length() && Character.isWhitespace(value.charAt(index))) {
            index++;
        }
        return index;
    }

    private static final class RabbitConfig {
        private final String host;
        private final String username;
        private final String password;

        private RabbitConfig(String host, String username, String password) {
            this.host = host;
            this.username = username;
            this.password = password;
        }
    }
}
