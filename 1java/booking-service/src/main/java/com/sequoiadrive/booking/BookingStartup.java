package com.sequoiadrive.booking;

import com.sequoiadrive.common.SqliteColumns;
import jakarta.annotation.PostConstruct;
import java.util.LinkedHashMap;
import java.util.Map;
import javax.sql.DataSource;
import org.springframework.boot.sql.init.dependency.DependsOnDatabaseInitialization;
import org.springframework.stereotype.Component;

/** Runs once after schema.sql and before the first request: the columns P5 and P6 added, for an older database. */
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
    }

    private final DataSource dataSource;

    BookingStartup(DataSource dataSource) {
        this.dataSource = dataSource;
    }

    @PostConstruct
    void run() {
        SqliteColumns.addMissing(dataSource, "reservations", ADDED_COLUMNS);
    }
}
