package com.sequoiadrive.migrate;

import org.flywaydb.core.Flyway;

/** Applies the migrations of one folder to one database. From the environment, so the password is on no command line. */
public final class Migrate {
    public static void main(String[] args) {
        var result = Flyway.configure()
                .dataSource(env("MIGRATE_URL"), env("MIGRATE_USER"), env("MIGRATE_PASSWORD"))
                .locations("filesystem:" + env("MIGRATE_DIR"))
                .failOnMissingLocations(true)
                .load()
                .migrate();
        System.out.println("migrations applied: " + result.migrationsExecuted);
    }

    private static String env(String name) {
        String value = System.getenv(name);
        if (value == null) {
            throw new IllegalStateException(name + " is not set: run scripts/migrate.py");
        }
        return value;
    }
}
