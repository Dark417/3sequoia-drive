package com.sequoiadrive.booking;

import com.sequoiadrive.common.Tokens;
import java.time.Clock;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.context.annotation.Bean;
import org.springframework.core.env.Environment;

@SpringBootApplication
public class BookingApplication {
    /** The only wall clock; the resolvers read time through it (tests put a fixed one in its place). */
    @Bean
    Clock clock() {
        return Clock.systemUTC();
    }

    /** Refuses to start without a JWT_SECRET of at least 32 characters (2python: load_secret). */
    @Bean
    Tokens tokens(Environment env) {
        return new Tokens(env.getProperty("JWT_SECRET"));
    }

    public static void main(String[] args) {
        SpringApplication.run(BookingApplication.class, args);
    }
}
