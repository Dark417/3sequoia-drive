package com.sequoiadrive.user;

import com.sequoiadrive.common.Emails;
import com.sequoiadrive.common.SqliteColumns;
import jakarta.annotation.PostConstruct;
import java.util.LinkedHashMap;
import java.util.Map;
import javax.sql.DataSource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.sql.init.dependency.DependsOnDatabaseInitialization;
import org.springframework.core.env.Environment;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

/** Runs once after schema.sql and before the first request: columns for an older database, then SEED_STAFF_EMAIL and SEED_ADMIN_EMAIL. */
@Component
@DependsOnDatabaseInitialization
class UserStartup {
    private static final Logger log = LoggerFactory.getLogger(UserStartup.class);
    static final Map<String, String> ADDED_COLUMNS = new LinkedHashMap<>();

    static { // P5
        ADDED_COLUMNS.put("role", "VARCHAR DEFAULT 'CUSTOMER' NOT NULL");
        ADDED_COLUMNS.put("full_name", "VARCHAR");
        ADDED_COLUMNS.put("phone", "VARCHAR");
        ADDED_COLUMNS.put("license_number", "VARCHAR");
        ADDED_COLUMNS.put("license_expires_on", "DATE");
    }

    private final DataSource dataSource;
    private final JdbcTemplate jdbc;
    private final Environment env;

    UserStartup(DataSource dataSource, JdbcTemplate jdbc, Environment env) {
        this.dataSource = dataSource;
        this.jdbc = jdbc;
        this.env = env;
    }

    @PostConstruct
    void run() {
        SqliteColumns.addMissing(dataSource, "users", ADDED_COLUMNS);
        seedStaff(env.getProperty("SEED_STAFF_EMAIL", ""), env.getProperty("APP_ENV"));
        seedAdmin(env.getProperty("SEED_ADMIN_EMAIL", ""), env.getProperty("APP_ENV"));
    }

    /** Card P5 D7: a CUSTOMER becomes STAFF; an ADMIN is never demoted. */
    void seedStaff(String raw, String appEnv) {
        seedRole("STAFF", "role = 'CUSTOMER'", raw, appEnv);
    }

    /** Card P6 D6. */
    void seedAdmin(String raw, String appEnv) {
        seedRole("ADMIN", "role IN ('CUSTOMER', 'STAFF')", raw, appEnv);
    }

    /** Give that registered account the role when `from` holds for it now. APP_ENV=local only; never creates an account. */
    private void seedRole(String role, String from, String raw, String appEnv) {
        if (raw.isBlank()) {
            return;
        }
        String name = "SEED_" + role + "_EMAIL";
        if (!"local".equals(appEnv)) {
            log.warn("{} is ignored: it works with APP_ENV=local only", name);
            return;
        }
        String email = Emails.normalize(raw);
        if (jdbc.update("UPDATE users SET role = ? WHERE email = ? AND " + from, role, email) == 1) {
            log.info("{}: the account is {} now", name, role);
        } else if (jdbc.queryForObject("SELECT count(*) FROM users WHERE email = ?", Integer.class, email) == 0) {
            log.info("{}: no such account yet; register it, then restart user-service", name);
        }
    }
}
