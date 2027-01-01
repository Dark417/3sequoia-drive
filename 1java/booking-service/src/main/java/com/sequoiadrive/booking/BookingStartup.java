package com.sequoiadrive.booking;

import com.sequoiadrive.common.SqliteColumns;
import jakarta.annotation.PostConstruct;
import java.util.LinkedHashMap;
import java.util.Map;
import javax.sql.DataSource;
import org.springframework.boot.sql.init.dependency.DependsOnDatabaseInitialization;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

/** Runs once after schema.sql and before the first request: the columns P5 to P7 added, for an older database, and their indexes. */
@Component
@DependsOnDatabaseInitialization
class BookingStartup {
    static final Map<String, String> ADDED_COLUMNS = new LinkedHashMap<>();

    static { // P5
        ADDED_COLUMNS.put("picked_up_at", "DATETIME");
        ADDED_COLUMNS.put("returned_at", "DATETIME");
        for (String number : new String[] {"odometer_out", "odometer_in", "fuel_out", "fuel_in", "late_fee_cents", "final_total_cents"}) {
            ADDED_COLUMNS.put(number, "INTEGER");
        }
        ADDED_COLUMNS.put("hold_key", "VARCHAR"); // P6
        ADDED_COLUMNS.put("booked_class", "VARCHAR");
        for (String text : new String[] {"pickup_location_id", "dropoff_location_id", "payment_method", "authorization_key"}) { // P7
            ADDED_COLUMNS.put(text, "VARCHAR");
        }
        ADDED_COLUMNS.put("move_pending", "BOOLEAN DEFAULT 0 NOT NULL");
        ADDED_COLUMNS.put("payment_pending", "BOOLEAN DEFAULT 0 NOT NULL");
        ADDED_COLUMNS.put("host_id", "VARCHAR"); // P9
        ADDED_COLUMNS.put("pickup_address", "VARCHAR"); // P9
        ADDED_COLUMNS.put("expires_at", "DATETIME"); // P9
        ADDED_COLUMNS.put("cancelled_by_host", "BOOLEAN DEFAULT 0 NOT NULL"); // P9
    }

    private final DataSource dataSource;

    BookingStartup(DataSource dataSource) {
        this.dataSource = dataSource;
    }

    @PostConstruct
    void run() {
        if (!SqliteColumns.isSqlite(dataSource)) {
            return;
        }
        SqliteColumns.addMissing(dataSource, "reservations", ADDED_COLUMNS);
        JdbcTemplate jdbc = new JdbcTemplate(dataSource); // the queries of Pending
        jdbc.execute("CREATE INDEX IF NOT EXISTS ix_reservations_move_pending ON reservations (move_pending)");
        jdbc.execute("CREATE INDEX IF NOT EXISTS ix_reservations_payment_pending ON reservations (payment_pending)");
    }
}
