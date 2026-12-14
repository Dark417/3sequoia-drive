package com.sequoiadrive.localcache;

import java.util.function.LongSupplier;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.context.annotation.Bean;

@SpringBootApplication
public class LocalCacheApplication {
    public static void main(String[] args) {
        SpringApplication.run(LocalCacheApplication.class, args);
    }

    /** Milliseconds on the monotonic clock; only differences mean anything. Tests replace this bean. */
    @Bean
    LongSupplier clock() {
        return () -> Math.floorDiv(System.nanoTime(), 1_000_000L);
    }

    @Bean
    CounterStore counterStore(LongSupplier clock) {
        return new CounterStore(clock);
    }
}
