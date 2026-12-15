package com.sequoiadrive.booking;

import jakarta.persistence.AttributeConverter;
import jakarta.persistence.Converter;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeFormatterBuilder;
import java.time.temporal.ChronoField;

/**
 * An instant stored as the text SQLAlchemy writes for {@code UtcDateTime} on SQLite: naive UTC,
 * {@code 2030-06-01 10:00:00.000000}. So rows written by either stack compare as text in the overlap condition.
 */
@Converter
class UtcDateTimeText implements AttributeConverter<Instant, String> {
    private static final DateTimeFormatter WRITE = DateTimeFormatter.ofPattern("uuuu-MM-dd HH:mm:ss.SSSSSS");
    private static final DateTimeFormatter READ = new DateTimeFormatterBuilder()
            .appendPattern("uuuu-MM-dd HH:mm:ss")
            .optionalStart().appendFraction(ChronoField.NANO_OF_SECOND, 0, 9, true).optionalEnd()
            .toFormatter();

    @Override
    public String convertToDatabaseColumn(Instant value) {
        return value == null ? null : WRITE.format(LocalDateTime.ofInstant(value, ZoneOffset.UTC));
    }

    @Override
    public Instant convertToEntityAttribute(String value) {
        return value == null ? null : LocalDateTime.parse(value, READ).toInstant(ZoneOffset.UTC);
    }
}
