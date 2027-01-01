package com.sequoiadrive.gateway;

import io.lettuce.core.ClientOptions;
import io.lettuce.core.SocketOptions;
import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.Semaphore;
import java.util.function.DoubleSupplier;
import java.util.function.LongSupplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.connection.RedisStandaloneConfiguration;
import org.springframework.data.redis.connection.lettuce.LettuceClientConfiguration;
import org.springframework.data.redis.connection.lettuce.LettuceConnectionFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.data.redis.core.script.RedisScript;

/**
 * The counters in Redis (GATEWAY_RL_STORE=redis), as 2python's RedisCounterStore: one sorted set per key, checked and
 * recorded by one Lua script (`infra/redis/record_and_allow.lua`, the file 2python runs). The time is the Redis
 * server's, so every gateway counts on one clock; `nowMs` replaces it (tests). Fails open as {@link LocalCacheClient}:
 * any failure allows the request, logs an ERROR at most every 10 s and starts a 5 s cool-down without requests; after
 * it one call probes and the others are allowed until it has answered; at most 10 calls are in flight. 1 s to connect
 * and 1 s for an answer; commands are refused, not queued, while the connection is down.
 */
final class RedisCounterStore implements RateLimitCounterStore, AutoCloseable {
    static final double LOG_EVERY_S = 10.0;
    static final double COOL_DOWN_S = 5.0;
    static final int MAX_CONCURRENT = 10;
    static final Duration CALL_TIMEOUT = Duration.ofSeconds(1);
    private static final Logger log = LoggerFactory.getLogger(RedisCounterStore.class);
    @SuppressWarnings("rawtypes")
    private static final RedisScript<List> SCRIPT = new DefaultRedisScript<>(scriptText(), List.class);

    private final LettuceConnectionFactory connections;
    private final StringRedisTemplate redis;
    private final String prefix;
    private final LongSupplier nowMs; // null: the clock of Redis
    private final DoubleSupplier clockSeconds; // only for the cool-down
    private final Semaphore slots = new Semaphore(MAX_CONCURRENT);
    private Double lastLogged;
    private Double retryAt; // set by a failure: no request before this time; null again after a success
    private boolean probing;
    private long failures;

    RedisCounterStore(String url, String prefix, LongSupplier nowMs, DoubleSupplier clockSeconds) {
        ClientOptions options = ClientOptions.builder()
                .socketOptions(SocketOptions.builder().connectTimeout(CALL_TIMEOUT).build())
                .disconnectedBehavior(ClientOptions.DisconnectedBehavior.REJECT_COMMANDS).build();
        this.connections = new LettuceConnectionFactory(
                (RedisStandaloneConfiguration) LettuceConnectionFactory.createRedisConfiguration(url),
                LettuceClientConfiguration.builder().commandTimeout(CALL_TIMEOUT).clientOptions(options).build());
        connections.afterPropertiesSet();
        connections.start();
        this.redis = new StringRedisTemplate(connections);
        this.prefix = prefix;
        this.nowMs = nowMs;
        this.clockSeconds = clockSeconds;
    }

    /** Keys `rl:<key>`, the clock of Redis and the monotonic clock. */
    RedisCounterStore(String url) {
        this(url, "rl:", null, () -> System.nanoTime() / 1e9);
    }

    StringRedisTemplate redis() {
        return redis;
    }

    @Override
    public void close() {
        connections.destroy();
    }

    @Override
    public Decision recordAndAllow(String key, List<Rule> rules) {
        if (rules.isEmpty() || cooling()) {
            return Decision.ALLOWED;
        }
        slots.acquireUninterruptibly();
        try {
            boolean probe;
            long failuresBefore;
            synchronized (this) { // admission and the failure snapshot in one step
                if (cooling()) { // a call ahead of this one failed while it waited
                    return Decision.ALLOWED;
                }
                probe = retryAt != null; // the cool-down is over and nothing has succeeded since
                if (probe && probing) {
                    return Decision.ALLOWED;
                }
                probing = probe;
                failuresBefore = failures;
            }
            try {
                return call(key, rules, failuresBefore);
            } finally {
                if (probe) {
                    synchronized (this) {
                        probing = false;
                    }
                }
            }
        } finally {
            slots.release();
        }
    }

    private synchronized boolean cooling() {
        return retryAt != null && clockSeconds.getAsDouble() < retryAt;
    }

    private Decision call(String key, List<Rule> rules, long failuresBefore) {
        Decision decision;
        try {
            List<String> args = new ArrayList<>();
            args.add(nowMs == null ? "" : Long.toString(nowMs.getAsLong()));
            args.add(UUID.randomUUID().toString().replace("-", ""));
            for (Rule r : rules) {
                args.add(Long.toString(r.limit()));
                args.add(Long.toString(r.windowMs()));
            }
            List<?> answer = redis.execute(SCRIPT, List.of(prefix + key), args.toArray());
            decision = new Decision(((Number) answer.get(0)).longValue() == 1, ((Number) answer.get(1)).longValue());
        } catch (RuntimeException e) { // connect error, time-out, an answer that is not the script's
            return failed(e);
        }
        synchronized (this) {
            if (failures == failuresBefore) { // an older call's late success must not end a newer cool-down
                retryAt = null;
            }
        }
        return decision;
    }

    private synchronized Decision failed(Throwable e) {
        double now = clockSeconds.getAsDouble();
        failures++;
        retryAt = now + COOL_DOWN_S;
        if (lastLogged == null || now - lastLogged >= LOG_EVERY_S) {
            lastLogged = now;
            log.error("Redis unavailable, allowing the request: {}: {}", e.getClass().getSimpleName(), e.getMessage());
        }
        return Decision.ALLOWED;
    }

    private static String scriptText() {
        try (InputStream in = RedisCounterStore.class.getResourceAsStream("/record_and_allow.lua")) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }
}
