package com.sequoiadrive.common;

import java.util.LinkedHashMap;
import java.util.Map;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.env.EnvironmentPostProcessor;
import org.springframework.core.Ordered;
import org.springframework.core.env.ConfigurableEnvironment;
import org.springframework.core.env.MapPropertySource;

/**
 * [SWITCH: DATABASE] local SQLite is what each service's application.properties says. When the service's database URL is
 * {@code jdbc:postgresql:} (dev, P8) this replaces the SQLite settings: the driver and the dialect, no schema.sql (the tables are
 * Flyway's, infra/db/migrations), and text parameters without a type, so that the instants the converters write as text
 * ({@code UtcDateTimeText}) go into {@code timestamp} columns and compare with them.
 */
public class PostgresSwitch implements EnvironmentPostProcessor, Ordered {
    public static boolean isPostgres(String url) {
        return url != null && url.startsWith("jdbc:postgresql:");
    }

    @Override
    public void postProcessEnvironment(ConfigurableEnvironment environment, SpringApplication application) {
        if (!isPostgres(environment.getProperty("spring.datasource.url"))) {
            return;
        }
        Map<String, Object> settings = new LinkedHashMap<>();
        settings.put("spring.datasource.driver-class-name", "org.postgresql.Driver");
        settings.put("spring.jpa.database-platform", "org.hibernate.dialect.PostgreSQLDialect");
        settings.put("spring.sql.init.mode", "never");
        settings.put("spring.datasource.hikari.data-source-properties.stringtype", "unspecified");
        environment.getPropertySources().addFirst(new MapPropertySource("postgres", settings));
    }

    @Override
    public int getOrder() {
        return Ordered.LOWEST_PRECEDENCE; // after application.properties is read
    }
}
