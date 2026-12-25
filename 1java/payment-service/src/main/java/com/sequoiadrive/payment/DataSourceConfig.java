package com.sequoiadrive.payment;

import com.sequoiadrive.common.SqliteFiles;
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
    /** Boot's own pool, except that the folder of a file database is created first (SQLite does not). */
    @Bean
    @ConfigurationProperties("spring.datasource.hikari")
    DataSource dataSource(DataSourceProperties properties) throws IOException {
        String url = properties.determineUrl();
        Path file = SqliteFiles.fileOf(url); // a plain path or a file: URI (review PR #2 round 3)
        if (file != null && file.toAbsolutePath().getParent() != null) {
            Files.createDirectories(file.toAbsolutePath().getParent());
        }
        return properties.initializeDataSourceBuilder().type(HikariDataSource.class).build();
    }
}
