package com.sequoiadrive.payment;

import java.time.Clock;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.context.annotation.Bean;

/** Simulated payments (P7). Only booking-service calls it, over gRPC; HTTP is /healthz alone. */
@SpringBootApplication
public class PaymentApplication {
    /** The only wall clock (tests may put a fixed one in its place). */
    @Bean
    Clock clock() {
        return Clock.systemUTC();
    }

    public static void main(String[] args) {
        SpringApplication.run(PaymentApplication.class, args);
    }
}
