package com.sequoiadrive.payment;

import com.sequoiadrive.common.SqliteColumns;
import jakarta.annotation.PostConstruct;
import java.util.LinkedHashMap;
import java.util.Map;
import javax.sql.DataSource;
import org.springframework.boot.sql.init.dependency.DependsOnDatabaseInitialization;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

/** Runs once after schema.sql and before the first call: the column P10 added, for an older ledger, and its index. */
@Component
@DependsOnDatabaseInitialization
class PaymentStartup {
    static final Map<String, String> ADDED_COLUMNS = new LinkedHashMap<>();

    static {
        ADDED_COLUMNS.put("host_id", "VARCHAR"); // P10
    }

    private final DataSource dataSource;

    PaymentStartup(DataSource dataSource) {
        this.dataSource = dataSource;
    }

    @PostConstruct
    void run() {
        if (!SqliteColumns.isSqlite(dataSource)) {
            return;
        }
        SqliteColumns.addMissing(dataSource, "ledger_entries", ADDED_COLUMNS);
        new JdbcTemplate(dataSource).execute("CREATE INDEX IF NOT EXISTS ix_ledger_entries_host_id ON ledger_entries (host_id)");
    }
}
