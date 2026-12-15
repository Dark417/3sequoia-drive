package com.sequoiadrive.fleet;

import com.sequoiadrive.common.SqliteColumns;
import jakarta.annotation.PostConstruct;
import java.util.LinkedHashMap;
import java.util.Map;
import javax.sql.DataSource;
import org.springframework.boot.sql.init.dependency.DependsOnDatabaseInitialization;
import org.springframework.stereotype.Component;

/** Runs once after schema.sql and before the first request: the columns P6 added, for an older database. */
@Component
@DependsOnDatabaseInitialization
class FleetStartup {
    /** Table to (column to definition). Older holds are a reservation's, of unknown age, without a code. */
    static final Map<String, Map<String, String>> ADDED_COLUMNS = new LinkedHashMap<>();

    static { // P6
        ADDED_COLUMNS.put("locations", Map.of("opening_hours", "VARCHAR"));
        ADDED_COLUMNS.put("vehicles", Map.of("retired_at", "DATETIME"));
        Map<String, String> holds = new LinkedHashMap<>();
        holds.put("kind", "VARCHAR DEFAULT 'RESERVATION' NOT NULL");
        holds.put("created_at", "DATETIME");
        holds.put("confirmation_code", "VARCHAR");
        ADDED_COLUMNS.put("vehicle_holds", holds);
    }

    private final DataSource dataSource;

    FleetStartup(DataSource dataSource) {
        this.dataSource = dataSource;
    }

    @PostConstruct
    void run() {
        ADDED_COLUMNS.forEach((table, columns) -> SqliteColumns.addMissing(dataSource, table, columns));
    }
}
