package com.sequoiadrive.fleet;

import com.sequoiadrive.common.SqliteColumns;
import jakarta.annotation.PostConstruct;
import java.util.LinkedHashMap;
import java.util.Map;
import javax.sql.DataSource;
import org.springframework.boot.sql.init.dependency.DependsOnDatabaseInitialization;
import org.springframework.stereotype.Component;

/** Runs once after schema.sql and before the first request: the columns P6, P7 and P9 added, for an older database. */
@Component
@DependsOnDatabaseInitialization
class FleetStartup {
    /** Table to (column to definition). Older holds are a reservation's, of unknown age, without a code. */
    static final Map<String, Map<String, String>> ADDED_COLUMNS = new LinkedHashMap<>();

    static { // P6
        Map<String, String> locations = new LinkedHashMap<>();
        locations.put("opening_hours", "VARCHAR");
        locations.put("airport_fee_cents", "INTEGER DEFAULT 0 NOT NULL"); // P7
        ADDED_COLUMNS.put("locations", locations);
        Map<String, String> vehicles = new LinkedHashMap<>();
        vehicles.put("retired_at", "DATETIME");
        vehicles.put("owner_id", "VARCHAR"); // P9
        vehicles.put("instant_book", "BOOLEAN DEFAULT 1 NOT NULL"); // P9
        vehicles.put("pickup_address", "VARCHAR"); // P9
        ADDED_COLUMNS.put("vehicles", vehicles);
        Map<String, String> holds = new LinkedHashMap<>();
        holds.put("kind", "VARCHAR DEFAULT 'RESERVATION' NOT NULL");
        holds.put("created_at", "DATETIME");
        holds.put("confirmation_code", "VARCHAR");
        holds.put("dropoff_location_id", "INTEGER"); // P7
        holds.put("daily_rate_cents", "INTEGER"); // PR13-4
        holds.put("airport_fee_cents", "INTEGER"); // PR13-4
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
