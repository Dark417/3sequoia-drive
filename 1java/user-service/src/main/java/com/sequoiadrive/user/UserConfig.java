package com.sequoiadrive.user;

import com.sequoiadrive.common.LocalCacheClient;
import com.sequoiadrive.common.Tokens;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.util.List;
import java.util.Set;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.env.Environment;

/** What 2python's user_service/main.py sets up at start-up: the secret, the clock and the login counter. */
@Configuration
class UserConfig {
    static final long BURST_WINDOW_MS = 1000;
    private static final Set<String> POLICY_FIELDS = Set.of("sustained_limit", "window_seconds", "burst_limit");

    @Bean
    Clock clock() {
        return Clock.systemUTC();
    }

    /** Refuses to start without a JWT_SECRET of at least 32 characters. */
    @Bean
    Tokens tokens(Environment env) {
        return new Tokens(env.getProperty("JWT_SECRET"));
    }

    /** Redis when REDIS_URL is set, else local-cache when LOCAL_CACHE_URL is set (both fail open), else counters in this process. */
    @Bean
    LoginCounter loginCounter(Environment env) throws IOException {
        List<LoginCounter.Rule> rules = loginRules(env.getProperty("GATEWAY_RL_POLICY_FILE", ""));
        // [SWITCH: RATE_LIMIT_STORE] REDIS_URL, then LOCAL_CACHE_URL (as 2python's user_service)
        String redisUrl = env.getProperty("REDIS_URL", "").strip();
        if (!redisUrl.isEmpty()) {
            return new RedisLoginCounter(redisUrl, rules);
        }
        String url = env.getProperty("LOCAL_CACHE_URL", "").strip();
        if (!url.isEmpty()) {
            return new LoginCounter.LocalCache(new LocalCacheClient(url), rules);
        }
        return new LoginCounter.InProcess(rules, () -> System.nanoTime() / 1_000_000);
    }

    /** The `login` policy of the same file as api-gateway, read once (2python: load_policy_file(...)["login"].rules()). */
    static List<LoginCounter.Rule> loginRules(String file) throws IOException {
        String text;
        if (file.strip().isEmpty()) {
            try (InputStream in = UserConfig.class.getResourceAsStream("/policies.json")) {
                text = new String(in.readAllBytes(), StandardCharsets.UTF_8);
            }
        } else {
            text = Files.readString(Path.of(file.strip()), StandardCharsets.UTF_8);
        }
        JsonNode policies = new ObjectMapper().readTree(text);
        if (policies == null || !policies.isObject() || policies.isEmpty()) {
            throw new IllegalStateException("policy file must be a non-empty JSON object");
        }
        policies.properties().forEach(e -> {
            JsonNode p = e.getValue();
            if (!p.isObject() || p.size() != POLICY_FIELDS.size() || !POLICY_FIELDS.stream().allMatch(p::has)) {
                throw new IllegalStateException("policy '" + e.getKey() + "' must have exactly sustained_limit, window_seconds, burst_limit");
            }
            for (String f : POLICY_FIELDS) {
                if (!p.get(f).isIntegralNumber() || !p.get(f).canConvertToInt() || p.get(f).intValue() < 1) {
                    throw new IllegalStateException("policy '" + e.getKey() + "': every value must be a positive integer");
                }
            }
        });
        JsonNode login = policies.get("login");
        if (login == null) {
            throw new IllegalStateException("the policy file has no 'login' policy");
        }
        return List.of(new LoginCounter.Rule(login.get("sustained_limit").intValue(), login.get("window_seconds").intValue() * 1000L),
                new LoginCounter.Rule(login.get("burst_limit").intValue(), BURST_WINDOW_MS));
    }
}
