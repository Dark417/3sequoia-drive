package com.sequoiadrive.booking;

import com.zaxxer.hikari.HikariDataSource;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import javax.sql.DataSource;
import org.springframework.boot.autoconfigure.jdbc.DataSourceProperties;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
class DataSourceConfig {
    private static final String PREFIX = "jdbc:sqlite:";

    /** Boot's own pool, except that the folder of a file database is created first (SQLite does not). */
    @Bean
    @ConfigurationProperties("spring.datasource.hikari")
    DataSource dataSource(DataSourceProperties properties) throws IOException {
        String url = properties.determineUrl();
        if (url.startsWith(PREFIX) && !url.contains(":memory:")) {
            Path parent = Path.of(url.substring(PREFIX.length()).split("\\?")[0]).toAbsolutePath().getParent();
            Files.createDirectories(parent);
        }
        return properties.initializeDataSourceBuilder().type(HikariDataSource.class).build();
    }
}
